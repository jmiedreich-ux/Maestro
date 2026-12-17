try {
  document.documentElement.dataset.theme = localStorage.getItem("maestro.theme") ||
    (matchMedia("(max-width:800px)").matches ? "dark" : "light");
} catch {}
const signOut = document.getElementById("wf-exit");
signOut.onclick = async () => {
  try {
    const r = await fetch("/api/v1/sessions/current", {
      method: "DELETE", headers: {"X-Maestro": "1"}
    });
    if (r.ok || r.status === 401) {
      try{for(const k of Object.keys(localStorage))if(k.startsWith("maestro.resume."))localStorage.removeItem(k);}catch{}
      return location.replace("/");
    }
  } catch {}
  document.getElementById("error").textContent = ("Sign out failed. Check your connection and retry.");
};
