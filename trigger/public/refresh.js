const ticket = location.hash.slice(1);
history.replaceState(null, "", "/");

function show(title, detail) {
  document.querySelector("h1").textContent = title;
  document.querySelector("p").textContent = detail;
}

async function start() {
  if (!ticket || document.visibilityState !== "visible" || document.prerendering) return;
  document.removeEventListener("visibilitychange", start);
  show("Requesting your report…", "Waiting for GitHub to accept the run.");
  let status;
  try {
    const result = await fetch("/.netlify/functions/refresh", {
      method: "POST", body: ticket, credentials: "omit", redirect: "error",
    });
    status = result.status;
  } catch {
    // A lost response does not tell us whether GitHub received the request.
  }
  if (status === 202) {
    show("Report requested", "GitHub accepted the run. You can close this tab and check your inbox in a few minutes.");
  } else if (status === 409) {
    show("No additional run started", "This link was already used or another request is in progress. Check your inbox for the latest report.");
  } else if (status === 429) {
    show("Refresh limit reached", "You can request three reports per hour. Try this email link again later.");
  } else if (status === 403 || status === 410) {
    show("Link expired or invalid", "Open the link in your latest report. Each link is valid for 48 hours.");
  } else {
    show("Couldn’t confirm the run", "Check GitHub Actions for Run Daily Predictions before starting another run manually.");
  }
}

document.addEventListener("visibilitychange", start);
start();
