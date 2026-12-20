const back = document.querySelector(".page .back");
if (back && document.referrer && history.length > 1) {
  try {
    if (new URL(document.referrer).origin === location.origin) {
      back.addEventListener("click", (event) => {
        if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        history.back();
      });
    }
  } catch { /* Legătura către pagina principală rămâne disponibilă. */ }
}

const withdrawalForm = document.getElementById("withdrawalForm");
if (withdrawalForm) {
  const button = withdrawalForm.querySelector("button[type=submit]");
  const status = document.getElementById("withdrawalStatus");
  button.disabled = false;
  withdrawalForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (button.disabled) return;
    button.disabled = true;
    status.dataset.error = "false";
    status.textContent = "Se transmite declarația…";
    try {
      const response = await fetch("/api/billing/withdrawal", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(Object.fromEntries(new FormData(withdrawalForm))),
        signal: AbortSignal.timeout(30000),
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok || !result.reference) throw new Error(result.error || result.message || "Declarația nu a putut fi confirmată.");
      withdrawalForm.reset();
      status.textContent = [result.message || "Declarația a fost înregistrată.", result.reference ? `Referința: ${result.reference}.` : ""].filter(Boolean).join(" ");
    } catch (error) {
      status.dataset.error = "true";
      status.textContent = `${error instanceof TypeError || error.name === "TimeoutError" ? "Conexiunea a fost întreruptă." : error.message} Încercați din nou sau folosiți adresa de e-mail de mai jos.`;
    } finally {
      button.disabled = false;
    }
  });
}
