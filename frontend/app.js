/**
 * Energybae Solar Load Calculator — Frontend Logic
 * Handles file upload, API communication, progress tracking, and results display.
 */

(function () {
  "use strict";

  // ===== DOM Elements =====
  const uploadZone = document.getElementById("upload-zone");
  const fileInput = document.getElementById("file-input");
  const stateIdle = document.getElementById("state-idle");
  const statePreview = document.getElementById("state-preview");
  const stateProcessing = document.getElementById("state-processing");
  const stateResults = document.getElementById("state-results");
  const stateError = document.getElementById("state-error");
  const fileNameEl = document.getElementById("file-name");
  const fileSizeEl = document.getElementById("file-size");
  const removeFileBtn = document.getElementById("remove-file");
  const analyzeBtn = document.getElementById("analyze-btn");
  const progressFill = document.getElementById("progress-fill");
  const progressStatus = document.getElementById("progress-status");
  const dataCards = document.getElementById("data-cards");
  const confidenceValue = document.getElementById("confidence-value");
  const confidenceFill = document.getElementById("confidence-fill");
  const downloadBtn = document.getElementById("download-btn");
  const uploadAnotherBtn = document.getElementById("upload-another-btn");
  const retryBtn = document.getElementById("retry-btn");
  const errorMessage = document.getElementById("error-message");

  let selectedFile = null;
  let excelFilename = null;

  // Initialize Lucide icons
  if (window.lucide) lucide.createIcons();

  // ===== State Management =====
  function showState(stateEl) {
    [stateIdle, statePreview, stateProcessing, stateResults, stateError].forEach(
      (s) => s.classList.add("hidden")
    );
    stateEl.classList.remove("hidden");
  }

  function formatFileSize(bytes) {
    if (bytes < 1024) return bytes + " B";
    if (bytes < 1048576) return (bytes / 1024).toFixed(1) + " KB";
    return (bytes / 1048576).toFixed(1) + " MB";
  }

  // ===== File Selection =====
  function handleFileSelect(file) {
    const ext = file.name.split(".").pop().toLowerCase();
    const allowed = ["pdf", "jpg", "jpeg", "png"];
    if (!allowed.includes(ext)) {
      showError("Unsupported file format. Please upload PDF, JPG, or PNG.");
      return;
    }
    if (file.size > 10 * 1024 * 1024) {
      showError("File too large. Maximum size is 10MB.");
      return;
    }
    selectedFile = file;
    fileNameEl.textContent = file.name;
    fileSizeEl.textContent = formatFileSize(file.size);
    showState(statePreview);
    if (window.lucide) lucide.createIcons();
  }

  // Upload zone click
  uploadZone.addEventListener("click", () => fileInput.click());
  fileInput.addEventListener("change", (e) => {
    if (e.target.files.length) handleFileSelect(e.target.files[0]);
  });

  // Drag & drop
  uploadZone.addEventListener("dragover", (e) => {
    e.preventDefault();
    uploadZone.classList.add("drag-over");
  });
  uploadZone.addEventListener("dragleave", () => {
    uploadZone.classList.remove("drag-over");
  });
  uploadZone.addEventListener("drop", (e) => {
    e.preventDefault();
    uploadZone.classList.remove("drag-over");
    if (e.dataTransfer.files.length) handleFileSelect(e.dataTransfer.files[0]);
  });

  // Remove file
  removeFileBtn.addEventListener("click", () => {
    selectedFile = null;
    fileInput.value = "";
    showState(stateIdle);
    if (window.lucide) lucide.createIcons();
  });

  // ===== Upload & Process =====
  const statusMessages = [
    "Uploading your bill...",
    "Extracting text from document...",
    "Analyzing bill data...",
    "Parsing consumer details...",
    "Calculating solar requirements...",
    "Generating Excel report...",
  ];

  async function uploadAndProcess() {
    if (!selectedFile) return;
    showState(stateProcessing);
    if (window.lucide) lucide.createIcons();

    // Animate progress
    let progress = 0;
    let msgIdx = 0;
    const progressInterval = setInterval(() => {
      progress = Math.min(progress + Math.random() * 8 + 2, 90);
      progressFill.style.width = progress + "%";
      if (progress > (msgIdx + 1) * 15 && msgIdx < statusMessages.length - 1) {
        msgIdx++;
        progressStatus.textContent = statusMessages[msgIdx];
      }
    }, 500);

    try {
      const formData = new FormData();
      formData.append("file", selectedFile);

      const controller = new AbortController();
      const timeoutMs = 240000;
      const timeoutId = setTimeout(() => controller.abort(), timeoutMs);
      const slowHintId = setTimeout(() => {
        progressStatus.textContent = "Server is processing... this can take a bit on free tier.";
      }, 45000);

      const resp = await fetch("/api/upload", {
        method: "POST",
        body: formData,
        signal: controller.signal,
      });

      clearTimeout(timeoutId);
      clearTimeout(slowHintId);
      clearInterval(progressInterval);

      if (!resp.ok) {
        const errData = await resp.json().catch(() => ({}));
        throw new Error(errData.detail || `Server error (${resp.status})`);
      }

      const data = await resp.json();
      if (data && data.status === "processing" && data.job_id) {
        progressFill.style.width = "95%";
        progressStatus.textContent = "Server is processing... please wait.";
        await pollJob(data.job_id);
        return;
      }

      progressFill.style.width = "100%";
      progressStatus.textContent = "Complete!";

      if (data.success) {
        setTimeout(() => showResults(data), 600);
      } else {
        throw new Error(data.message || "Processing failed");
      }
    } catch (err) {
      clearInterval(progressInterval);
      if (err && err.name === "AbortError") {
        showError("Request timed out. Please try again (free-tier servers can be slow).");
      } else {
        showError(err.message);
      }
    }
  }

  async function pollJob(jobId) {
    const maxMs = 8 * 60 * 1000;
    const start = Date.now();
    while (Date.now() - start < maxMs) {
      await new Promise((r) => setTimeout(r, 2000));
      const r = await fetch(`/api/status/${encodeURIComponent(jobId)}`);
      const d = await r.json().catch(() => null);
      if (!r.ok) {
        throw new Error((d && (d.detail || d.message)) || `Server error (${r.status})`);
      }
      if (d && d.status === "processing") {
        continue;
      }
      if (d && d.status === "failed") {
        throw new Error(d.message || "Processing failed");
      }
      if (d && d.status === "done") {
        progressFill.style.width = "100%";
        progressStatus.textContent = "Complete!";
        setTimeout(() => showResults(d), 400);
        return;
      }
    }
    throw new Error("Processing is taking too long. Please try again.");
  }

  analyzeBtn.addEventListener("click", uploadAndProcess);

  // ===== Display Results =====
  function showResults(response) {
    showState(stateResults);
    excelFilename = response.excel_filename;
    const d = response.extracted_data || {};

    // Build data cards
    const fields = [
      { label: "Consumer Name", value: d.consumer_name, highlight: false },
      { label: "Consumer No", value: d.consumer_number, highlight: false },
      { label: "Billing Month", value: d.billing_month, highlight: false },
      { label: "Units Consumed", value: d.units_consumed ? d.units_consumed + " kWh" : "-", highlight: true },
      { label: "Bill Amount", value: d.bill_amount ? "₹" + Number(d.bill_amount).toLocaleString("en-IN") : "-", highlight: true },
      { label: "Sanctioned Load", value: d.sanctioned_load_kw ? d.sanctioned_load_kw + " kW" : "-", highlight: false },
      { label: "Connection Type", value: d.connection_type, highlight: false },
      { label: "Due Date", value: d.due_date || "-", highlight: false },
      { label: "Meter No", value: d.meter_number || "-", highlight: false },
      { label: "Method", value: response.extraction_method || "-", highlight: false },
    ];

    dataCards.innerHTML = fields
      .filter((f) => f.value && f.value !== "-")
      .map(
        (f) => `<div class="data-card">
        <div class="data-card-label">${f.label}</div>
        <div class="data-card-value${f.highlight ? " highlight" : ""}">${f.value}</div>
      </div>`
      )
      .join("");

    // Confidence
    const conf = Math.round((response.confidence_score || 0.8) * 100);
    confidenceValue.textContent = conf + "%";
    setTimeout(() => (confidenceFill.style.width = conf + "%"), 100);

    // Show Google Sheets link if available
    const sheetUrl = response.sheet_url;
    const sheetsBtn = document.getElementById("sheets-btn");
    if (sheetsBtn && sheetUrl) {
      sheetsBtn.style.display = "inline-flex";
      sheetsBtn.onclick = async () => {
        try {
          if (navigator.clipboard && navigator.clipboard.writeText) {
            await navigator.clipboard.writeText(sheetUrl);
            const prevText = sheetsBtn.textContent;
            sheetsBtn.textContent = "Link copied";
            setTimeout(() => {
              sheetsBtn.textContent = prevText;
              if (window.lucide) lucide.createIcons();
            }, 1200);
          } else {
            window.open(sheetUrl, "_blank");
          }
        } catch (_) {
          window.open(sheetUrl, "_blank");
        }
      };
    } else if (sheetsBtn) {
      sheetsBtn.style.display = "none";
    }

    if (window.lucide) lucide.createIcons();
  }

  // ===== Download =====
  downloadBtn.addEventListener("click", () => {
    if (!excelFilename) {
      showError("No Excel file available for download.");
      return;
    }

    const url = "/api/download/" + encodeURIComponent(excelFilename);
    fetch(url)
      .then((resp) => {
        if (!resp.ok) {
          return resp
            .json()
            .catch(() => ({}))
            .then((d) => {
              throw new Error(d.detail || `Download failed (${resp.status})`);
            });
        }
        return resp.blob();
      })
      .then((blob) => {
        const blobUrl = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = blobUrl;
        a.download = excelFilename;
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(blobUrl);
      })
      .catch((err) => showError(err.message));
  });

  // ===== Error =====
  function showError(msg) {
    errorMessage.textContent = msg;
    showState(stateError);
    if (window.lucide) lucide.createIcons();
  }

  // ===== Reset =====
  function resetAll() {
    selectedFile = null;
    excelFilename = null;
    fileInput.value = "";
    progressFill.style.width = "0%";
    progressStatus.textContent = statusMessages[0];
    confidenceFill.style.width = "0%";
    dataCards.innerHTML = "";
    showState(stateIdle);
    if (window.lucide) lucide.createIcons();
  }

  uploadAnotherBtn.addEventListener("click", resetAll);
  retryBtn.addEventListener("click", resetAll);
})();
