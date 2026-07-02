// ---------------------------------------------------------------------------
// Sunburst attendance rings — conic-gradient built from data attributes
// ---------------------------------------------------------------------------
function paintRings() {
  document.querySelectorAll("[data-ring]").forEach((el) => {
    const pct = Math.max(0, Math.min(100, parseFloat(el.dataset.ring)));
    const color = el.dataset.ringColor || "#2f9e5b";
    const track = "rgba(28,34,51,0.08)";
    const deg = (pct / 100) * 360;
    el.style.background = `conic-gradient(${color} ${deg}deg, ${track} ${deg}deg)`;
  });
}

// ---------------------------------------------------------------------------
// Notification sending (dashboard risk chips + detail page button)
// ---------------------------------------------------------------------------
function sendNotification(studentId, { onStart, onDone } = {}) {
  if (onStart) onStart();
  return fetch(`/student/${studentId}/notify`, { method: "POST" })
    .then((r) => r.json())
    .then((data) => {
      if (onDone) onDone(data);
      return data;
    })
    .catch((err) => {
      if (onDone) onDone({ ok: false, detail: String(err) });
    });
}

function wireDetailPage() {
  const btn = document.getElementById("notify-btn");
  if (!btn) return;
  const statusBox = document.getElementById("notify-status");
  const studentId = btn.dataset.studentId;

  btn.addEventListener("click", () => {
    sendNotification(studentId, {
      onStart: () => {
        btn.disabled = true;
        btn.textContent = "Sending…";
        statusBox.className = "notify-status show";
        statusBox.textContent = "Contacting SMS gateway…";
      },
      onDone: (data) => {
        btn.disabled = false;
        btn.textContent = "Send Notification Now";
        if (data.ok) {
          statusBox.className = "notify-status show ok";
          statusBox.textContent = `Sent successfully to the registered contact number. (Message SID: ${data.sid})`;
        } else if (data.simulated) {
          statusBox.className = "notify-status show warn";
          statusBox.textContent = data.detail;
        } else {
          statusBox.className = "notify-status show err";
          statusBox.textContent = "Could not send: " + (data.detail || "unknown error");
        }
        setTimeout(() => window.location.reload(), 1800);
      },
    });
  });
}

function wireDashboardChips() {
  document.querySelectorAll("[data-notify-chip]").forEach((chip) => {
    chip.addEventListener("click", (e) => {
      e.preventDefault();
      const studentId = chip.dataset.notifyChip;
      const original = chip.textContent;
      sendNotification(studentId, {
        onStart: () => { chip.textContent = "Sending…"; chip.style.opacity = 0.6; },
        onDone: (data) => {
          chip.style.opacity = 1;
          chip.textContent = data.ok ? "Sent ✓" : (data.simulated ? "Simulated ⚠" : "Failed ✕");
          setTimeout(() => { chip.textContent = original; }, 2500);
        },
      });
    });
  });
}

document.addEventListener("DOMContentLoaded", () => {
  paintRings();
  wireDetailPage();
  wireDashboardChips();
});
