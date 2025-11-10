# Sharo - Complete Setup Guide

## 📋 Prerequisites

- Debian 12 server
- Python 3.11+
- NGINX
- Cloudflare account (for tunnel)

## 🚀 Installation Steps

### 1. Install System Dependencies

```bash
sudo apt update
sudo apt install python3 python3-venv python3-pip nginx -y
```

### 2. Create Application Directory

```bash
sudo mkdir -p /var/www/sharo
sudo chown $USER:$USER /var/www/sharo
cd /var/www/sharo
```

### 3. Create Directory Structure

```bash
mkdir -p templates static uploads
```

### 4. Copy Application Files

Place the following files in their respective directories:
- `main.py` → `/var/www/sharo/`
- `requirements.txt` → `/var/www/sharo/`
- `index.html` → `/var/www/sharo/templates/`
- `style.css` → `/var/www/sharo/static/`
- `script.js` → `/var/www/sharo/static/`

### 5. Set Up Python Virtual Environment

```bash
cd /var/www/sharo
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 6. Test the Application

```bash
uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

Visit `http://localhost:8000` to verify it works. Press Ctrl+C to stop.

### 7. Configure NGINX

```bash
sudo nano /etc/nginx/sites-available/sharo
```

Paste the NGINX configuration (update paths and domain):

```nginx
limit_req_zone $binary_remote_addr zone=upload:10m rate=5r/h;

server {
    listen 80;
    server_name localhost;  # Change for production
    
    client_max_body_size 100M;
    client_body_timeout 300s;
    
    location /static/ {
        alias /var/www/sharo/static/;
        expires 7d;
    }
    
    location /upload {
        limit_req zone=upload burst=2 nodelay;
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_connect_timeout 300s;
        proxy_send_timeout 300s;
        proxy_read_timeout 300s;
    }
    
    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }
    
    location /uploads/ {
        deny all;
    }
}
```

Enable the site:

```bash
sudo ln -s /etc/nginx/sites-available/sharo /etc/nginx/sites-enabled/
sudo nginx -t
sudo systemctl restart nginx
```

### 8. Set Up Systemd Service

```bash
sudo nano /etc/systemd/system/sharo.service
```

Paste the service configuration, then:

```bash
sudo systemctl daemon-reload
sudo systemctl enable sharo
sudo systemctl start sharo
sudo systemctl status sharo
```

### 9. Configure Permissions

```bash
sudo chown -R www-data:www-data /var/www/sharo/uploads
sudo chmod 755 /var/www/sharo/uploads
```

## 🌐 Cloudflare Tunnel Setup

### 1. Install Cloudflared

```bash
curl -L https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64.deb -o cloudflared.deb
sudo dpkg -i cloudflared.deb
```

### 2. Authenticate

```bash
cloudflared tunnel login
```

### 3. Create Tunnel

```bash
cloudflared tunnel create sharo
```

Note the tunnel ID from the output.

### 4. Configure Tunnel

```bash
nano ~/.cloudflared/config.yml
```

Add:

```yaml
tunnel: YOUR_TUNNEL_ID
credentials-file: /home/YOUR_USER/.cloudflared/YOUR_TUNNEL_ID.json

ingress:
  - hostname: your-domain.com
    service: http://localhost:80
  - service: http_status:404
```

### 5. Create DNS Record

```bash
cloudflared tunnel route dns sharo your-domain.com
```

### 6. Run Tunnel as Service

```bash
sudo cloudflared service install
sudo systemctl start cloudflared
sudo systemctl enable cloudflared
```

## 🔧 Monitoring & Maintenance

### Check Service Status

```bash
sudo systemctl status sharo
sudo systemctl status nginx
sudo systemctl status cloudflared
```

### View Logs

```bash
# Sharo logs
sudo journalctl -u sharo -f

# NGINX logs
sudo tail -f /var/log/nginx/error.log
sudo tail -f /var/log/nginx/access.log
```

### Manual Cleanup

```bash
cd /var/www/sharo
source venv/bin/activate
python3 -c "import asyncio; from main import cleanup_expired_files; asyncio.run(cleanup_expired_files())"
```

### Database Maintenance

```bash
# Check database size
ls -lh /var/www/sharo/database.db

# Backup database
cp database.db database.db.backup

# Vacuum database (optimize)
sqlite3 database.db "VACUUM;"
```

## 🔒 Security Best Practices

1. **Firewall Configuration**
   ```bash
   sudo ufw allow 22/tcp    # SSH
   sudo ufw allow 80/tcp    # HTTP
   sudo ufw allow 443/tcp   # HTTPS (if needed)
   sudo ufw enable
   ```

2. **Regular Updates**
   ```bash
   sudo apt update && sudo apt upgrade -y
   ```

3. **Monitor Disk Space**
   ```bash
   df -h /var/www/sharo/uploads
   ```

4. **Set up log rotation**
   ```bash
   sudo nano /etc/logrotate.d/sharo
   ```
   
   Add:
   ```
   /var/log/nginx/sharo*.log {
       daily
       missingok
       rotate 14
       compress
       delaycompress
       notifempty
       create 0640 www-data adm
       sharedscripts
       postrotate
           systemctl reload nginx > /dev/null
       endscript
   }
   ```

## 📊 Performance Tuning

### For Low-Resource Servers

Edit `/etc/systemd/system/sharo.service`:

```ini
# Use single worker for very limited resources
ExecStart=/var/www/sharo/venv/bin/uvicorn main:app --host 127.0.0.1 --port 8000 --workers 1

# Stricter memory limits
MemoryMax=150M
```

### NGINX Worker Optimization

Edit `/etc/nginx/nginx.conf`:

```nginx
worker_processes 2;  # Match CPU cores (or 1 for Pentium G3240)
worker_rlimit_nofile 4096;

events {
    worker_connections 1024;
    use epoll;
}
```

## 🐛 Troubleshooting

### Service Won't Start

```bash
# Check for errors
sudo journalctl -u sharo -n 50

# Verify Python path
which python3
/var/www/sharo/venv/bin/python --version

# Check file permissions
ls -la /var/www/sharo/
```

### Upload Fails

```bash
# Check NGINX error log
sudo tail -f /var/log/nginx/error.log

# Verify upload directory permissions
ls -la /var/www/sharo/uploads/

# Check disk space
df -h
```

### Rate Limit Issues

```bash
# Reset NGINX rate limit (clears zone)
sudo systemctl restart nginx

# Adjust rate limit in /etc/nginx/sites-available/sharo
# Change: rate=5r/h to rate=10r/h (or desired rate)
```

## 📱 Optional Enhancements

### Add QR Code Generation

Install qrcode library:
```bash
source venv/bin/activate
pip install qrcode[pil]
```

Add to `main.py` in the upload response:
```python
import qrcode
import io
import base64

# Generate QR code
qr = qrcode.QRCode(version=1, box_size=10, border=5)
qr.add_data(f"{request.url.scheme}://{request.url.netloc}/d/{file_id}")
qr.make(fit=True)
img = qr.make_image(fill_color="black", back_color="white")

buffer = io.BytesIO()
img.save(buffer, format='PNG')
qr_base64 = base64.b64encode(buffer.getvalue()).decode()

return {
    # ... existing response
    "qr_code": f"data:image/png;base64,{qr_base64}"
}
```

### Enable HTTPS with Let's Encrypt

```bash
sudo apt install certbot python3-certbot-nginx -y
sudo certbot --nginx -d your-domain.com
sudo systemctl reload nginx
```

## 📝 Configuration Variables

Edit `main.py` to customize:

```python
MAX_FILE_SIZE = 100 * 1024 * 1024  # 100MB
RATE_LIMIT_MAX = 5  # uploads per hour
RATE_LIMIT_WINDOW = 3600  # 1 hour in seconds
```

## 🎉 You're Done!

Your Sharo instance should now be running at your domain with:
- ✅ Automatic file expiry
- ✅ Rate limiting
- ✅ Secure HTTPS (via Cloudflare)
- ✅ Low resource usage
- ✅ Background cleanup

Test by uploading a file and sharing the link!