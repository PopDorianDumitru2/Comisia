// Proba gratuită și simulările cumpărate. Plata se face pe pagina Stripe;
// aici se află doar ce mai are candidatul și cele două pachete.
import { accountState, ensureAccountSession, openAccount, setupAccount } from "./account.js";

export const sessionsLabel = (n) => n === 1 ? "o simulare" : `${n} ${n % 100 === 0 || n % 100 > 19 ? "de " : ""}simulări`;

// Ce vede candidatul pe prima pagină, după ce mai are.
export function offer(state) {
  if (!state?.enabled) return { entry: "free", note: "" };
  if (state.sessions > 0) return { entry: "paid", note: `Mai aveți ${sessionsLabel(state.sessions)}.` };
  if (state.trial) return { entry: "trial", note: state.account_required && !state.authenticated
    ? "Prima probă este gratuită, cu un cont: un interviu scurt, cu doi membri ai comisiei."
    : "Prima probă este gratuită: un interviu scurt, cu doi membri ai comisiei." };
  return { entry: "pay", note: "Proba gratuită nu este disponibilă. Alegeți un pachet ca să continuați cu toată comisia." };
}

const $ = (selector) => document.querySelector(selector);
const VOICE = { free: "Intrați cu microfonul", paid: "Intrați cu microfonul", trial: "Proba gratuită cu microfonul", pay: "Intrați cu microfonul" };
const WRITTEN = { free: "Exersați în scris", paid: "Exersați în scris", trial: "Proba gratuită în scris", pay: "Exersați în scris" };
let state = { enabled: false };

async function call(path, body) {
  if (body && state.account_required && accountState().authenticated) await ensureAccountSession();
  const response = await fetch(`/api/billing${path}`, body ? {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), signal: AbortSignal.timeout(30000),
  } : undefined);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = new Error(data.error || "Plata nu poate fi deschisă acum. Încercați din nou.");
    error.status = response.status;
    throw error;
  }
  return data;
}

function show(next) {
  state = next;
  const { entry, note } = offer(state);
  const label = (button, text) => { button.lastChild.textContent = text; };
  label($("#liveButton"), VOICE[entry]);
  label($("#mockButton"), WRITTEN[entry]);
  $("#navPricing").hidden = !state.enabled;
  $("#balance").hidden = !note;
  $("#balance").textContent = note;
  $("#ownCode").hidden = !state.code;
  $("#ownCode strong").textContent = state.code || "";
  $("#accountPurchaseHint").hidden = !state.account_required || state.authenticated;
  $("#codeForm").hidden = state.account_required && !state.authenticated;
  $("#codeLabel").textContent = state.account_required ? "Aveți un cod de la o achiziție anterioară?" : "Aveți deja un cod?";
  $("#codeForm button").textContent = state.account_required ? "Asociați codul" : "Folosiți codul";
  $("#claimBrowser").hidden = !state.authenticated || !state.legacy_available;
  $("#accountPrices").hidden = !state.enabled;
  $("#accountBalance").textContent = state.enabled ? state.sessions > 0 ? `Mai aveți ${sessionsLabel(state.sessions)} în cont.` : "Momentan nu aveți simulări cumpărate." : "";
}

const say = (text) => { $("#payNotice").textContent = text; };

export function openPrices(text = "") {
  say(text);
  $("#navPricing").click();
}

// true = poate începe; altfel se deschide contul sau prețurile.
export function mayEnter() {
  if (state.enabled && state.account_required && !state.authenticated) {
    openAccount();
    return false;
  }
  if (offer(state).entry !== "pay") return true;
  openPrices();
  return false;
}

export async function refreshBilling() {
  try { show(await call("")); } catch { /* fără plată, rămâne cum e */ }
}

let confirming = false;
async function returnFromPayment() {
  const url = new URL(window.location.href);
  const paid = url.searchParams.get("plata");
  if (!paid || confirming || !state.enabled) return;
  const clear = () => {
    const current = new URL(window.location.href);
    current.searchParams.delete("plata");
    window.history.replaceState(window.history.state, "", current);
  };
  if (paid === "anulata") { clear(); openPrices("Plata a fost anulată. Nu s-a încasat nimic."); return; }
  if (state.account_required && !state.authenticated) {
    openAccount("Autentificați-vă în contul folosit la cumpărare pentru a vedea simulările.");
    return;
  }
  confirming = true;
  try {
    for (let attempt = 0; attempt < 4; attempt += 1) {
      try {
        show(await call("/confirm", { session_id: paid }));
        clear();
        openPrices(`Plata a reușit. Aveți ${sessionsLabel(state.sessions)}.`);
        return;
      } catch (error) {
        if (error.status === 401 || error.status === 403) { openAccount(error.message); return; }
        await new Promise((r) => setTimeout(r, 2500));
      }
    }
    openPrices("Plata încă se procesează. Reîncărcați pagina peste un minut; simulările apar singure.");
  } finally { confirming = false; }
}

export async function setupBilling() {
  for (const button of document.querySelectorAll("[data-pack]")) {
    button.addEventListener("click", async () => {
      if (state.account_required && accountState().authenticated && !state.authenticated) {
        try { await ensureAccountSession(); await refreshBilling(); }
        catch (error) { say(error.message); return; }
      }
      if (state.account_required && (!state.authenticated || !state.email_verified)) {
        const message = state.authenticated ? "Confirmați adresa de e-mail înainte de plată." : "Autentificați-vă pentru a cumpăra simulări.";
        if (accountState().enabled) openAccount(message, true);
        else say("Autentificarea nu este disponibilă momentan. Reîncărcați pagina.");
        return;
      }
      const consent = $("#acceptTerms");
      if (!consent.checked) {
        say("Pentru a continua la plată, acceptați termenii și solicitați începerea serviciului.");
        consent.focus();
        consent.reportValidity();
        return;
      }
      const all = document.querySelectorAll("[data-pack]");
      all.forEach((b) => { b.disabled = true; });
      say("Se deschide pagina de plată…");
      try {
        window.location.assign((await call("/checkout", { pack: button.dataset.pack, accept_terms: true })).url);
      } catch (error) {
        say(error.message);
        if (state.account_required && (error.status === 401 || error.status === 403)) openAccount(error.message, true);
        all.forEach((b) => { b.disabled = false; });
      }
    });
  }
  // Înapoi din pagina Stripe cu butonul browserului.
  window.addEventListener("pageshow", (event) => {
    if (!event.persisted) return;
    document.querySelectorAll("[data-pack]").forEach((b) => { b.disabled = false; });
    say("");
  });
  $("#codeForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    if (state.account_required && (!state.authenticated || !state.email_verified)) {
      openAccount(state.authenticated ? "Confirmați adresa de e-mail înainte de asocierea codului." : "Autentificați-vă pentru a asocia codul.", true);
      return;
    }
    try {
      show(await call("/redeem", { code: $("#codeInput").value }));
      $("#codeInput").value = "";
      say(state.sessions ? `${state.account_required ? "Cod asociat contului." : "Cod acceptat."} Mai aveți ${sessionsLabel(state.sessions)}.` : "Cod corect, dar simulările lui au fost folosite.");
    } catch (error) { say(error.message); }
  });
  $("#claimBrowser").addEventListener("click", async () => {
    if (!state.email_verified) { openAccount("Confirmați adresa de e-mail înainte de asocierea achiziției.", true); return; }
    try {
      show(await call("/redeem", { from_browser: true }));
      say("Achiziția din acest browser a fost asociată contului dumneavoastră.");
    } catch (error) { say(error.message); }
  });
  await setupAccount(async () => {
    await refreshBilling();
    // Confirmarea plății se poate relua după autentificare sau după o reconectare.
    void returnFromPayment();
  });
  await refreshBilling();
  if (state.enabled) await returnFromPayment();
}
