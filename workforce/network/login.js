try {
  document.documentElement.dataset.theme = localStorage.getItem("maestro.theme") ||
    (matchMedia("(max-width:800px)").matches ? "dark" : "light");
} catch {}
const form = document.querySelector("form");
sessionStorage.removeItem("key");
if (/^#[A-Za-z0-9_-]{43}$/.test(location.hash)) history.replaceState(null, "", "/");
form.onsubmit = async (event) => {
  event.preventDefault();
  const message = document.querySelector("#error");
  const submit = form.querySelector("button");
  submit.disabled = true;
  submit.textContent = "Signing in…";
  message.textContent = "";
  try {
    const response = await fetch("/api/v1/sessions", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Maestro": "1" },
      body: JSON.stringify(Object.fromEntries(new FormData(form))),
    });
    if (!response.ok)
      throw Error((await response.json()).error || "Unable to sign in.");
    location.reload();
  } catch (error) {
    message.textContent = error instanceof TypeError
      ? "Can’t reach Maestro. Check your connection and try signing in again."
      : error.message;
    submit.disabled = false;
    submit.textContent = "Sign in to Maestro";
    form.elements.password.focus();
    form.elements.password.value = "";
  }
};
