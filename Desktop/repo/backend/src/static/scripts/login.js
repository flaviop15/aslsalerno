const form = document.getElementById("login-form");
const email = document.getElementById("email");
const password = document.getElementById("password");
const button = document.getElementById("login-btn");
const error = document.getElementById("login-error");

// Enable "Accedi" only when both fields are non-empty.
function syncButton() {
  button.disabled = email.value.trim() === "" || password.value.trim() === "";
}

email.addEventListener("input", syncButton);
password.addEventListener("input", syncButton);
// Hide a previous error as soon as the user edits the form.
[email, password].forEach((el) =>
  el.addEventListener("input", () => {
    if (error) error.hidden = true;
  })
);
syncButton();

// Verify the credentials against the backend before navigating.
form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (button.disabled) return;

  button.disabled = true;
  if (error) error.hidden = true;

  try {
    const res = await fetch("/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        email: email.value.trim(),
        password: password.value,
      }),
    });
    const payload = await res.json().catch(() => ({}));

    if (!res.ok) {
      throw new Error(payload.detail || "Accesso non riuscito");
    }
    window.location.href = payload.redirect || "/navigation";
  } catch (err) {
    if (error) {
      error.textContent = err.message;
      error.hidden = false;
    }
    button.disabled = false;
  }
});
