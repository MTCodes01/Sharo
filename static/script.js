// Sharo Frontend Logic with Authentication

let selectedFile = null;
let isAuthenticated = false;
let currentUser = null;

// DOM Elements - Auth
const loggedOutStatus = document.getElementById("loggedOutStatus");
const loggedInStatus = document.getElementById("loggedInStatus");
const currentUsername = document.getElementById("currentUsername");
const showLoginBtn = document.getElementById("showLoginBtn");
const showRegisterBtn = document.getElementById("showRegisterBtn");
const logoutBtn = document.getElementById("logoutBtn");
const viewFilesBtn = document.getElementById("viewFilesBtn");
const loginModal = document.getElementById("loginModal");
const registerModal = document.getElementById("registerModal");
const myFilesModal = document.getElementById("myFilesModal");
const loginForm = document.getElementById("loginForm");
const registerForm = document.getElementById("registerForm");
const closeLoginBtn = document.getElementById("closeLoginBtn");
const closeRegisterBtn = document.getElementById("closeRegisterBtn");
const closeFilesBtn = document.getElementById("closeFilesBtn");
const authRequired = document.getElementById("authRequired");
const uploadForm = document.getElementById("uploadForm");
const authRequiredLoginBtn = document.getElementById("authRequiredLoginBtn");
const filesContainer = document.getElementById("filesContainer");

// DOM Elements - Upload
const dropZone = document.getElementById("dropZone");
const fileInput = document.getElementById("fileInput");
const fileInfo = document.getElementById("fileInfo");
const fileName = document.getElementById("fileName");
const fileSize = document.getElementById("fileSize");
const uploadBtn = document.getElementById("uploadBtn");
const uploadProgress = document.getElementById("uploadProgress");
const progressBar = document.getElementById("progressBar");
const resultSection = document.getElementById("resultSection");
const uploadSection = document.getElementById("uploadSection");
const errorSection = document.getElementById("errorSection");
const errorMessage = document.getElementById("errorMessage");
const downloadLink = document.getElementById("downloadLink");
const copyBtn = document.getElementById("copyBtn");
const uploadAnotherBtn = document.getElementById("uploadAnotherBtn");
const expirySelect = document.getElementById("expirySelect");
const maxDownloads = document.getElementById("maxDownloads");
const customId = document.getElementById("customId");

// ============= AUTHENTICATION FUNCTIONS =============

// Check authentication status on load
async function checkAuth() {
  try {
    const response = await fetch("/auth/me", {
      credentials: "include"
    });
    
    if (response.ok) {
      const data = await response.json();
      setAuthState(true, data.username);
    } else {
      setAuthState(false);
    }
  } catch (error) {
    setAuthState(false);
  }
}

// Set authentication UI state
function setAuthState(authenticated, username = null) {
  isAuthenticated = authenticated;
  currentUser = username;
  
  if (authenticated) {
    loggedOutStatus.classList.add("hidden");
    loggedInStatus.classList.remove("hidden");
    currentUsername.textContent = username;
    authRequired.classList.add("hidden");
    uploadForm.classList.remove("hidden");
  } else {
    loggedOutStatus.classList.remove("hidden");
    loggedInStatus.classList.add("hidden");
    authRequired.classList.remove("hidden");
    uploadForm.classList.add("hidden");
  }
}

// Show/hide modals
function showModal(modal) {
  modal.classList.remove("hidden");
}

function hideModal(modal) {
  modal.classList.add("hidden");
}

// Login handler
loginForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  
  const username = document.getElementById("loginUsername").value;
  const password = document.getElementById("loginPassword").value;
  
  const formData = new FormData();
  formData.append("username", username);
  formData.append("password", password);
  
  try {
    const response = await fetch("/auth/login", {
      method: "POST",
      body: formData,
      credentials: "include"
    });
    
    if (!response.ok) {
      const error = await response.json();
      throw new Error(error.detail || "Login failed");
    }
    
    const data = await response.json();
    setAuthState(true, data.username);
    hideModal(loginModal);
    loginForm.reset();
    hideError();
    showSuccess("Login successful!");
  } catch (error) {
    showError(error.message);
  }
});

// Register handler
registerForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  
  const username = document.getElementById("registerUsername").value;
  const password = document.getElementById("registerPassword").value;
  
  const formData = new FormData();
  formData.append("username", username);
  formData.append("password", password);
  
  try {
    const response = await fetch("/auth/register", {
      method: "POST",
      body: formData
    });
    
    if (!response.ok) {
      const error = await response.json();
      throw new Error(error.detail || "Registration failed");
    }
    
    hideModal(registerModal);
    registerForm.reset();
    showSuccess("Registration successful! Please login.");
    showModal(loginModal);
  } catch (error) {
    showError(error.message);
  }
});

// Logout handler
logoutBtn.addEventListener("click", async () => {
  try {
    await fetch("/auth/logout", {
      method: "POST",
      credentials: "include"
    });
    
    setAuthState(false);
    selectedFile = null;
    fileInput.value = "";
    fileInfo.classList.add("hidden");
    hideError();
    showSuccess("Logged out successfully");
  } catch (error) {
    showError("Logout failed");
  }
});

// View files handler
viewFilesBtn.addEventListener("click", async () => {
  showModal(myFilesModal);
  await loadUserFiles();
});

// Load user's files
async function loadUserFiles() {
  filesContainer.innerHTML = '<p class="text-gray-500 text-center py-4">Loading...</p>';
  
  try {
    const response = await fetch("/my-files", {
      credentials: "include"
    });
    
    if (!response.ok) {
      throw new Error("Failed to load files");
    }
    
    const data = await response.json();
    
    if (data.files.length === 0) {
      filesContainer.innerHTML = '<p class="text-gray-500 text-center py-8">No files uploaded yet</p>';
      return;
    }
    
    filesContainer.innerHTML = data.files.map(file => `
      <div class="bg-gray-50 rounded-lg p-4 border border-gray-200">
        <div class="flex justify-between items-start">
          <div class="flex-1">
            <p class="font-semibold text-gray-800 mb-1">${escapeHtml(file.filename)}</p>
            <p class="text-sm text-gray-600">Size: ${file.file_size_mb} MB</p>
            <p class="text-sm text-gray-600">Downloads: ${file.downloads}</p>
            <p class="text-sm text-gray-600">Expires: ${new Date(file.expires_at).toLocaleString()}</p>
          </div>
          <a href="${file.download_url}" target="_blank" class="bg-blue-500 text-white px-4 py-2 rounded-lg hover:bg-blue-600 transition-colors text-sm">
            Download
          </a>
        </div>
      </div>
    `).join('');
  } catch (error) {
    filesContainer.innerHTML = '<p class="text-red-500 text-center py-4">Failed to load files</p>';
  }
}

// Modal event listeners
showLoginBtn.addEventListener("click", () => showModal(loginModal));
showRegisterBtn.addEventListener("click", () => showModal(registerModal));
authRequiredLoginBtn.addEventListener("click", () => showModal(loginModal));
closeLoginBtn.addEventListener("click", () => hideModal(loginModal));
closeRegisterBtn.addEventListener("click", () => hideModal(registerModal));
closeFilesBtn.addEventListener("click", () => hideModal(myFilesModal));

// Close modals on outside click
[loginModal, registerModal, myFilesModal].forEach(modal => {
  modal.addEventListener("click", (e) => {
    if (e.target === modal) {
      hideModal(modal);
    }
  });
});

// ============= FILE UPLOAD FUNCTIONS =============

// Format file size
function formatFileSize(bytes) {
  if (bytes === 0) return "0 Bytes";
  const k = 1024;
  const sizes = ["Bytes", "KB", "MB", "GB"];
  const i = Math.floor(Math.log(bytes) / Math.log(k));
  return Math.round((bytes / Math.pow(k, i)) * 100) / 100 + " " + sizes[i];
}

// Escape HTML to prevent XSS
function escapeHtml(text) {
  const div = document.createElement('div');
  div.textContent = text;
  return div.innerHTML;
}

// Handle file selection
function handleFile(file) {
  if (!file) return;

  // Validate file size (4 GiB)
  if (file.size > 4 * 1024 * 1024 * 1024) {
    showError("File is too large. Maximum size is 150MB.");
    return;
  }

  if (file.size === 0) {
    showError("Cannot upload empty file.");
    return;
  }

  selectedFile = file;
  fileName.textContent = file.name;
  fileSize.textContent = formatFileSize(file.size);
  fileInfo.classList.remove("hidden");
  hideError();
}

// Drag and drop handlers
dropZone.addEventListener("dragover", (e) => {
  e.preventDefault();
  dropZone.classList.add("drag-over");
});

dropZone.addEventListener("dragleave", () => {
  dropZone.classList.remove("drag-over");
});

dropZone.addEventListener("drop", (e) => {
  e.preventDefault();
  dropZone.classList.remove("drag-over");

  const files = e.dataTransfer.files;
  if (files.length > 0) {
    handleFile(files[0]);
  }
});

// File input handler
fileInput.addEventListener("change", (e) => {
  const files = e.target.files;
  if (files.length > 0) {
    handleFile(files[0]);
  }
});

// Upload handler
uploadBtn.addEventListener("click", async () => {
  if (!isAuthenticated) {
    showError("Please login to upload files.");
    showModal(loginModal);
    return;
  }

  if (!selectedFile) {
    showError("Please select a file first.");
    return;
  }

  const formData = new FormData();
  formData.append("file", selectedFile);
  formData.append("expiry", expirySelect.value);
  formData.append("max_downloads", maxDownloads.value || "0");

  if (customId.value.trim()) {
    formData.append("custom_id", customId.value.trim());
  }

  // Show progress
  uploadBtn.disabled = true;
  uploadProgress.classList.remove("hidden");
  fileInfo.classList.add("hidden");
  hideError();

  try {
    const response = await fetch("/upload", {
      method: "POST",
      body: formData,
      credentials: "include"
    });

    progressBar.style.width = "100%";

    if (!response.ok) {
      const error = await response.json();
      throw new Error(error.detail || "Upload failed");
    }

    const result = await response.json();
    showResult(result);
  } catch (error) {
    showError(error.message);
    uploadBtn.disabled = false;
    uploadProgress.classList.add("hidden");
    fileInfo.classList.remove("hidden");
  }
});

// Show result
function showResult(result) {
  uploadSection.classList.add("hidden");
  resultSection.classList.remove("hidden");

  const fullUrl = window.location.origin + result.download_url;
  downloadLink.value = fullUrl;

  const expiryDate = new Date(result.expiry_time);
  document.getElementById("expiryInfo").textContent = expiryDate.toLocaleString();
  document.getElementById("downloadsInfo").textContent = result.max_downloads;
}

// Copy to clipboard
copyBtn.addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(downloadLink.value);
    const originalText = copyBtn.textContent;
    copyBtn.textContent = "Copied!";
    copyBtn.classList.add("copied");

    setTimeout(() => {
      copyBtn.textContent = originalText;
      copyBtn.classList.remove("copied");
    }, 2000);
  } catch (error) {
    // Fallback for older browsers
    downloadLink.select();
    document.execCommand("copy");
    copyBtn.textContent = "Copied!";
    setTimeout(() => {
      copyBtn.textContent = "Copy";
    }, 2000);
  }
});

// Upload another file
uploadAnotherBtn.addEventListener("click", () => {
  // Reset form
  selectedFile = null;
  fileInput.value = "";
  fileInfo.classList.add("hidden");
  uploadProgress.classList.add("hidden");
  progressBar.style.width = "0%";
  uploadBtn.disabled = false;
  customId.value = "";
  maxDownloads.value = "0";
  expirySelect.value = "1d";

  // Show upload section
  uploadSection.classList.remove("hidden");
  resultSection.classList.add("hidden");
  hideError();
});

// ============= UI HELPERS =============

// Error handling
function showError(message) {
  errorMessage.textContent = message;
  errorSection.classList.remove("hidden");
  setTimeout(() => {
    hideError();
  }, 5000);
}

function hideError() {
  errorSection.classList.add("hidden");
}

// Success notification
function showSuccess(message) {
  // Create temporary success notification
  const successDiv = document.createElement("div");
  successDiv.className = "fixed top-4 right-4 bg-green-500 text-white px-6 py-3 rounded-lg shadow-lg z-50";
  successDiv.textContent = message;
  document.body.appendChild(successDiv);
  
  setTimeout(() => {
    successDiv.remove();
  }, 3000);
}

// Initialize on page load
checkAuth();