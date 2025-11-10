import mimetypes
import os
import sqlite3
import secrets
import time
import hashlib
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional
import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, File, UploadFile, Form, HTTPException, Request, Response, Depends, Cookie
from fastapi.responses import StreamingResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from apscheduler.schedulers.asyncio import AsyncIOScheduler

# Configuration
UPLOAD_DIR = Path("uploads")
UPLOAD_DIR.mkdir(exist_ok=True)
DB_PATH = "database.db"
MAX_FILE_SIZE = 4 * 1024 * 1024 * 1024  # 4 GiB
RATE_LIMIT_WINDOW = 3600  # 1 hour
RATE_LIMIT_MAX = 10
CHUNK_SIZE = 1024 * 1024  # 1MB chunks for better performance
SESSION_EXPIRY = 86400  # 24 hours

# Rate limiting storage (IP -> [timestamps])
rate_limit_store = {}

# Session storage: session_token -> {user_id, created_at, last_activity}
session_store = {}

# ============= SESSION AUTHENTICATION SYSTEM =============

def generate_session_token() -> str:
    """Generate a cryptographically secure session token"""
    return secrets.token_urlsafe(32)

def create_session(user_id: str) -> str:
    """Create a new session and return the token"""
    token = generate_session_token()
    session_store[token] = {
        "user_id": user_id,
        "created_at": time.time(),
        "last_activity": time.time()
    }
    return token

def validate_session(token: str) -> Optional[str]:
    """Validate session token and return user_id if valid"""
    if not token or token not in session_store:
        return None
    
    session = session_store[token]
    current_time = time.time()
    
    # Check if session expired
    if current_time - session["created_at"] > SESSION_EXPIRY:
        del session_store[token]
        return None
    
    # Update last activity
    session["last_activity"] = current_time
    return session["user_id"]

def delete_session(token: str):
    """Delete a session"""
    if token in session_store:
        del session_store[token]

async def cleanup_expired_sessions():
    """Remove expired sessions from memory"""
    current_time = time.time()
    expired_tokens = [
        token for token, session in session_store.items()
        if current_time - session["created_at"] > SESSION_EXPIRY
    ]
    
    for token in expired_tokens:
        del session_store[token]
    
    if expired_tokens:
        print(f"[Session Cleanup] Removed {len(expired_tokens)} expired sessions")

async def get_current_user(
    session_token: Optional[str] = Cookie(None)
) -> str:
    """
    Dependency function to validate session token from cookies.
    Returns user_id if valid, raises 401 if invalid/missing.
    """
    if not session_token:
        raise HTTPException(
            status_code=401,
            detail="Not authenticated - session token missing"
        )
    
    user_id = validate_session(session_token)
    if not user_id:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired session token"
        )
    
    return user_id

# ============= END SESSION AUTHENTICATION SYSTEM =============

# Database setup
def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS files (
            id TEXT PRIMARY KEY,
            original_filename TEXT NOT NULL,
            stored_filename TEXT NOT NULL,
            upload_time REAL NOT NULL,
            expiry_time REAL NOT NULL,
            max_downloads INTEGER NOT NULL,
            current_downloads INTEGER DEFAULT 0,
            file_size INTEGER NOT NULL,
            checksum TEXT NOT NULL,
            is_downloading INTEGER DEFAULT 0,
            user_id TEXT
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS rate_limits (
            ip TEXT NOT NULL,
            timestamp REAL NOT NULL
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id TEXT PRIMARY KEY,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            created_at REAL NOT NULL
        )
    """)
    c.execute("CREATE INDEX IF NOT EXISTS idx_expiry ON files(expiry_time)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_rate_ip ON rate_limits(ip)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_user_files ON files(user_id)")
    conn.commit()
    conn.close()

# Cleanup expired files
async def cleanup_expired_files():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    
    current_time = time.time()
    
    # Get expired files (but not currently being downloaded)
    c.execute("""
        SELECT id, stored_filename FROM files 
        WHERE (expiry_time <= ? OR current_downloads >= max_downloads)
        AND is_downloading = 0
    """, (current_time,))
    expired = c.fetchall()
    
    # Delete files and DB entries
    for file_id, stored_filename in expired:
        file_path = UPLOAD_DIR / stored_filename
        if file_path.exists():
            try:
                file_path.unlink()
            except Exception as e:
                print(f"[Cleanup] Error deleting {stored_filename}: {e}")
                continue
        c.execute("DELETE FROM files WHERE id = ?", (file_id,))
    
    # Cleanup old rate limit entries
    cutoff = current_time - RATE_LIMIT_WINDOW
    c.execute("DELETE FROM rate_limits WHERE timestamp < ?", (cutoff,))
    
    conn.commit()
    conn.close()
    
    if expired:
        print(f"[Cleanup] Removed {len(expired)} expired files")

async def clean_all():
    """Utility to clean all files and reset DB (for testing)"""
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    
    c.execute("SELECT stored_filename FROM files")
    all_files = c.fetchall()
    
    for (stored_filename,) in all_files:
        file_path = UPLOAD_DIR / stored_filename
        if file_path.exists():
            try:
                file_path.unlink()
            except Exception as e:
                print(f"[Clean All] Error deleting {stored_filename}: {e}")
    
    c.execute("DELETE FROM files")
    c.execute("DELETE FROM rate_limits")
    
    conn.commit()
    conn.close()
    print("[Clean All] All files and database entries removed")

# Scheduler setup
@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    init_db()
    scheduler = AsyncIOScheduler()
    scheduler.add_job(cleanup_expired_files, 'interval', minutes=5)
    scheduler.add_job(cleanup_expired_sessions, 'interval', minutes=10)
    scheduler.start()
    print("[Startup] Database initialized, cleanup scheduler started")
    yield
    # Shutdown
    scheduler.shutdown()

app = FastAPI(lifespan=lifespan)
templates = Jinja2Templates(directory="templates")
app.mount("/static", StaticFiles(directory="static"), name="static")

# Rate limiting helper
def check_rate_limit(ip: str) -> bool:
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    
    current_time = time.time()
    cutoff = current_time - RATE_LIMIT_WINDOW
    
    # Count recent uploads
    c.execute("SELECT COUNT(*) FROM rate_limits WHERE ip = ? AND timestamp > ?", (ip, cutoff))
    count = c.fetchone()[0]
    
    conn.close()
    return count < RATE_LIMIT_MAX

def record_upload(ip: str):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("INSERT INTO rate_limits (ip, timestamp) VALUES (?, ?)", (ip, time.time()))
    conn.commit()
    conn.close()

# Generate short ID
def generate_id(length: int = 8) -> str:
    return secrets.token_urlsafe(length)[:length]

# Calculate file checksum
def calculate_checksum(file_path: Path) -> str:
    """Calculate SHA256 checksum of file"""
    sha256_hash = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(CHUNK_SIZE), b""):
            sha256_hash.update(chunk)
    return sha256_hash.hexdigest()

def hash_password(password: str) -> str:
    """Hash password using SHA256 (consider using bcrypt in production)"""
    return hashlib.sha256(password.encode()).hexdigest()

# ============= AUTHENTICATION ROUTES =============

@app.post("/auth/register")
async def register(username: str = Form(...), password: str = Form(...)):
    """Register a new user"""
    if len(username) < 3 or len(password) < 6:
        raise HTTPException(
            status_code=400,
            detail="Username must be 3+ chars, password 6+ chars"
        )
    
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    
    # Check if username exists
    c.execute("SELECT user_id FROM users WHERE username = ?", (username,))
    if c.fetchone():
        conn.close()
        raise HTTPException(status_code=409, detail="Username already exists")
    
    # Create user
    user_id = generate_id(12)
    password_hash = hash_password(password)
    c.execute(
        "INSERT INTO users (user_id, username, password_hash, created_at) VALUES (?, ?, ?, ?)",
        (user_id, username, password_hash, time.time())
    )
    conn.commit()
    conn.close()
    
    return {
        "message": "User registered successfully",
        "user_id": user_id,
        "username": username
    }

@app.post("/auth/login")
async def login(response: Response, username: str = Form(...), password: str = Form(...)):
    """Login and receive session token via cookie"""
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    
    c.execute(
        "SELECT user_id, password_hash FROM users WHERE username = ?",
        (username,)
    )
    result = c.fetchone()
    conn.close()
    
    if not result:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    
    user_id, stored_hash = result
    password_hash = hash_password(password)
    
    if password_hash != stored_hash:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    
    # Create session
    session_token = create_session(user_id)
    
    # Set secure HTTP-only cookie
    response.set_cookie(
        key="session_token",
        value=session_token,
        httponly=True,
        secure=False,  # Set to True in production with HTTPS
        samesite="lax",
        max_age=SESSION_EXPIRY
    )
    
    return {
        "message": "Login successful",
        "user_id": user_id,
        "username": username
    }

@app.post("/auth/logout")
async def logout(
    response: Response,
    session_token: Optional[str] = Cookie(None)
):
    """Logout and invalidate session"""
    if session_token:
        delete_session(session_token)
    
    response.delete_cookie("session_token")
    return {"message": "Logged out successfully"}

@app.get("/auth/me")
async def get_current_user_info(user_id: str = Depends(get_current_user)):
    """Get current authenticated user info"""
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    
    c.execute("SELECT username, created_at FROM users WHERE user_id = ?", (user_id,))
    result = c.fetchone()
    conn.close()
    
    if not result:
        raise HTTPException(status_code=404, detail="User not found")
    
    username, created_at = result
    return {
        "user_id": user_id,
        "username": username,
        "created_at": datetime.fromtimestamp(created_at).isoformat()
    }

# ============= END AUTHENTICATION ROUTES =============

# Routes
@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})

@app.post("/upload")
async def upload_file(
    request: Request,
    file: UploadFile = File(...),
    expiry: str = Form(...),
    custom_id: Optional[str] = Form(None),
    max_downloads: int = Form(0),
    user_id: str = Depends(get_current_user)  # PROTECTED: Requires authentication
):
    
    # Rate limiting
    client_ip = request.client.host
    if not check_rate_limit(client_ip):
        raise HTTPException(status_code=429, detail="Rate limit exceeded. Try again later.")
    
    # Parse expiry
    expiry_map = {
        "1h": 3600,
        "6h": 21600,
        "1d": 86400,
        "3d": 259200,
        "7d": 604800
    }
    
    if expiry not in expiry_map:
        raise HTTPException(status_code=400, detail="Invalid expiry time")
    
    expiry_seconds = expiry_map[expiry]
    expiry_time = time.time() + expiry_seconds
    
    # Generate or validate custom ID
    if custom_id:
        if len(custom_id) < 3 or len(custom_id) > 20 or not custom_id.isalnum():
            raise HTTPException(status_code=400, detail="Custom ID must be 3-20 alphanumeric characters")
        
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("SELECT id FROM files WHERE id = ?", (custom_id,))
        if c.fetchone():
            conn.close()
            raise HTTPException(status_code=409, detail="Custom ID already exists")
        conn.close()
        file_id = custom_id
    else:
        file_id = generate_id()
    
    # Save file with proper streaming and size validation
    stored_filename = f"{file_id}_{secrets.token_hex(4)}"
    file_path = UPLOAD_DIR / stored_filename
    temp_file_path = UPLOAD_DIR / f"{stored_filename}.tmp"

    bytes_written = 0
    
    try:
        # Write to temporary file first
        with open(temp_file_path, "wb") as buffer:
            while True:
                # Read chunk from upload
                chunk = await file.read(CHUNK_SIZE)
                if not chunk:
                    break
                
                bytes_written += len(chunk)
                
                # Check size limit during upload
                if bytes_written > MAX_FILE_SIZE:
                    buffer.close()
                    if temp_file_path.exists():
                        temp_file_path.unlink()
                    raise HTTPException(status_code=413, detail=f"File too large (max {MAX_FILE_SIZE // (1024*1024)}MB)")
                
                buffer.write(chunk)
        
        # Validate file wasn't empty
        if bytes_written == 0:
            if temp_file_path.exists():
                temp_file_path.unlink()
            raise HTTPException(status_code=400, detail="Empty file")
        
        # Verify file was written completely
        actual_size = temp_file_path.stat().st_size
        if actual_size != bytes_written:
            temp_file_path.unlink()
            raise HTTPException(
                status_code=500, 
                detail=f"File write verification failed: expected {bytes_written}, got {actual_size}"
            )
        
        # Calculate checksum for integrity
        checksum = calculate_checksum(temp_file_path)
        
        # Move temp file to final location atomically
        temp_file_path.rename(file_path)
        
    except HTTPException:
        raise
    except Exception as e:
        # Cleanup on any error
        if temp_file_path.exists():
            temp_file_path.unlink()
        if file_path.exists():
            file_path.unlink()
        raise HTTPException(status_code=500, detail=f"Upload failed: {str(e)}")
    finally:
        await file.close()
    
    # Save to database with user_id
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        INSERT INTO files (id, original_filename, stored_filename, upload_time, expiry_time, 
                          max_downloads, file_size, checksum, user_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (file_id, file.filename, stored_filename, time.time(), expiry_time, 
          max_downloads or 999999, bytes_written, checksum, user_id))
    conn.commit()
    conn.close()
    
    # Record rate limit
    record_upload(client_ip)
    
    return {
        "id": file_id,
        "filename": file.filename,
        "file_size": bytes_written,
        "checksum": checksum[:16] + "...",  # Show partial checksum
        "expiry_time": datetime.fromtimestamp(expiry_time).isoformat(),
        "max_downloads": max_downloads or "unlimited",
        "download_url": f"/d/{file_id}"
    }


@app.get("/clean_all")
async def clean_all_endpoint(user_id: str = Depends(get_current_user)):
    """PROTECTED: Requires authentication"""
    await clean_all()
    return {"detail": "All files and database entries removed"}

@app.get("/d/{file_id}")
async def download_file(file_id: str, request: Request):
    """Public endpoint - no authentication required for downloads"""
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    
    try:
        c.execute("""
            SELECT original_filename, stored_filename, expiry_time, max_downloads, 
                   current_downloads, file_size, checksum
            FROM files WHERE id = ?
        """, (file_id,))
        
        result = c.fetchone()
        
        if not result:
            raise HTTPException(status_code=404, detail="File not found")
        
        original_filename, stored_filename, expiry_time, max_downloads, current_downloads, file_size, checksum = result
        
        # Check expiry
        if time.time() > expiry_time:
            raise HTTPException(status_code=410, detail="File expired")
        
        # Verify file exists
        file_path = UPLOAD_DIR / stored_filename
        if not file_path.exists():
            raise HTTPException(status_code=404, detail="File not found on disk")
        
        # Verify file size matches database
        actual_size = file_path.stat().st_size
        if actual_size != file_size:
            raise HTTPException(
                status_code=500, 
                detail="File integrity check failed: size mismatch"
            )
        
        # Check if this is a Range request (partial content)
        range_header = request.headers.get("range")
        is_range_request = range_header is not None
        
        # Only increment download counter for NEW downloads (not Range requests)
        # Range requests are continuation of the same download
        if not is_range_request:
            # Check download limit ONLY on initial request
            if current_downloads >= max_downloads:
                raise HTTPException(status_code=410, detail="Download limit reached")
            
            # Increment download counter
            c.execute("UPDATE files SET current_downloads = current_downloads + 1 WHERE id = ?", (file_id,))
            conn.commit()
        
        # Prepare mime type
        mime_type, _ = mimetypes.guess_type(original_filename)
        mime_type = mime_type or "application/octet-stream"
        
        # Handle Range requests manually for better control
        if is_range_request:
            # Parse range header (e.g., "bytes=0-1023")
            range_str = range_header.replace("bytes=", "")
            start, end = range_str.split("-")
            start = int(start) if start else 0
            end = int(end) if end else file_size - 1
            
            # Validate range
            if start >= file_size or end >= file_size or start > end:
                raise HTTPException(status_code=416, detail="Range Not Satisfiable")
            
            content_length = end - start + 1
            
            def iter_range():
                with open(file_path, "rb") as f:
                    f.seek(start)
                    remaining = content_length
                    while remaining > 0:
                        chunk_size = min(CHUNK_SIZE, remaining)
                        chunk = f.read(chunk_size)
                        if not chunk:
                            break
                        remaining -= len(chunk)
                        yield chunk
            
            return StreamingResponse(
                iter_range(),
                status_code=206,
                media_type=mime_type,
                headers={
                    "Content-Range": f"bytes {start}-{end}/{file_size}",
                    "Content-Length": str(content_length),
                    "Accept-Ranges": "bytes",
                    "Content-Disposition": f'attachment; filename="{original_filename}"',
                    "Cache-Control": "no-cache"
                }
            )
        else:
            # Full file download
            def iter_file():
                with open(file_path, "rb") as f:
                    while chunk := f.read(CHUNK_SIZE):
                        yield chunk
            
            return StreamingResponse(
                iter_file(),
                media_type=mime_type,
                headers={
                    "Content-Length": str(file_size),
                    "Accept-Ranges": "bytes",
                    "Content-Disposition": f'attachment; filename="{original_filename}"',
                    "Cache-Control": "no-cache",
                    "X-File-Checksum": checksum[:16]  # Partial checksum for verification
                }
            )
        
    finally:
        conn.close()

@app.get("/status/{file_id}")
async def get_status(file_id: str):
    """Public endpoint - no authentication required"""
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    
    c.execute("""
        SELECT original_filename, expiry_time, max_downloads, current_downloads, file_size, checksum
        FROM files WHERE id = ?
    """, (file_id,))
    
    result = c.fetchone()
    conn.close()
    
    if not result:
        raise HTTPException(status_code=404, detail="File not found")
    
    original_filename, expiry_time, max_downloads, current_downloads, file_size, checksum = result
    
    remaining_time = max(0, expiry_time - time.time())
    remaining_downloads = max(0, max_downloads - current_downloads)
    
    return {
        "filename": original_filename,
        "file_size": file_size,
        "file_size_mb": round(file_size / (1024 * 1024), 2),
        "checksum": checksum,
        "expires_in_seconds": int(remaining_time),
        "expires_at": datetime.fromtimestamp(expiry_time).isoformat(),
        "remaining_downloads": remaining_downloads if max_downloads < 999999 else "unlimited",
        "current_downloads": current_downloads
    }

@app.get("/verify/{file_id}")
async def verify_file(file_id: str):
    """Public endpoint - no authentication required"""
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    
    c.execute("""
        SELECT stored_filename, file_size, checksum
        FROM files WHERE id = ?
    """, (file_id,))
    
    result = c.fetchone()
    conn.close()
    
    if not result:
        raise HTTPException(status_code=404, detail="File not found")
    
    stored_filename, expected_size, expected_checksum = result
    
    file_path = UPLOAD_DIR / stored_filename
    if not file_path.exists():
        return {
            "valid": False,
            "error": "File not found on disk"
        }
    
    actual_size = file_path.stat().st_size
    if actual_size != expected_size:
        return {
            "valid": False,
            "error": f"Size mismatch: expected {expected_size}, got {actual_size}"
        }
    
    actual_checksum = calculate_checksum(file_path)
    if actual_checksum != expected_checksum:
        return {
            "valid": False,
            "error": "Checksum mismatch"
        }
    
    return {
        "valid": True,
        "file_size": actual_size,
        "checksum": actual_checksum
    }

@app.get("/my-files")
async def get_user_files(user_id: str = Depends(get_current_user)):
    """PROTECTED: Get all files uploaded by current user"""
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    
    c.execute("""
        SELECT id, original_filename, file_size, upload_time, expiry_time, 
               max_downloads, current_downloads
        FROM files 
        WHERE user_id = ?
        ORDER BY upload_time DESC
    """, (user_id,))
    
    files = []
    for row in c.fetchall():
        file_id, filename, size, upload_time, expiry_time, max_dl, current_dl = row
        files.append({
            "id": file_id,
            "filename": filename,
            "file_size_mb": round(size / (1024 * 1024), 2),
            "uploaded_at": datetime.fromtimestamp(upload_time).isoformat(),
            "expires_at": datetime.fromtimestamp(expiry_time).isoformat(),
            "downloads": f"{current_dl}/{max_dl if max_dl < 999999 else 'unlimited'}",
            "download_url": f"/d/{file_id}"
        })
    
    conn.close()
    return {"files": files, "count": len(files)}

# Manual cleanup endpoint (optional, can be restricted)
@app.post("/admin/cleanup")
async def manual_cleanup(user_id: str = Depends(get_current_user)):
    """PROTECTED: Requires authentication"""
    await cleanup_expired_files()
    return {"status": "cleanup completed"}

# Health check endpoint
@app.get("/health")
async def health_check():
    """Public endpoint"""
    return {
        "status": "healthy",
        "upload_dir_exists": UPLOAD_DIR.exists(),
        "max_file_size_mb": MAX_FILE_SIZE // (1024 * 1024),
        "active_sessions": len(session_store)
    }