// Firebase gestionează autentificarea, iar serverul Comisia validează identitatea.
const SDK = "https://www.gstatic.com/firebasejs/13.5.1/";
const $ = (selector) => document.querySelector(selector);
const IDENTITY_STORAGE = "comisia-account-id";
let state = { enabled: false, authenticated: false };
let auth, sdk, onChange = () => {}, lastToken = "", creating = false, returnToPrices = false, deleting = false;
let syncing = Promise.resolve();

export const accountState = () => state;

async function request(path = "", body) {
  const response = await fetch(`/api/auth${path}`, body === undefined ? { signal: AbortSignal.timeout(20000) } : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), signal: AbortSignal.timeout(20000),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || "Autentificarea nu este disponibilă momentan.");
  return data;
}

function notice(text = "") { $("#accountNotice").textContent = text; }

function render() {
  $("#navAccount").hidden = !state.enabled;
  $("#navAccount").textContent = state.authenticated ? "Contul meu" : "Autentificare";
  $("#accountSignedOut").hidden = !state.enabled || state.authenticated || !sdk;
  $("#accountSignedIn").hidden = !state.authenticated;
  $("#accountIntro").hidden = state.authenticated;
  $("#accountIdentity").textContent = state.email || "";
  $("#accountInitial").textContent = (state.email || "").slice(0, 1).toUpperCase();
  $("#accountVerification").hidden = !state.authenticated || state.email_verified;
  $("#accountLogout").disabled = !sdk;
  $("#accountResend").disabled = !sdk;
  $("#accountVerified").disabled = !sdk;
  $("#accountDelete").disabled = !sdk;
  if (!state.authenticated) showDelete(false);
  $("#account h2").textContent = state.authenticated ? "Contul dumneavoastră" : creating ? "Creați un cont" : "Autentificare";
  $("#accountSubmit").textContent = creating ? "Creați contul" : "Autentificați-vă";
  $("#accountToggle").textContent = creating ? "Am deja un cont" : "Creați un cont";
  $("#accountPassword").autocomplete = creating ? "new-password" : "current-password";
  $("#accountPassword").minLength = creating ? 6 : 1;
}

function showDelete(open) {
  $("#accountDeleteConfirm").hidden = !open;
  $("#accountDelete").setAttribute("aria-expanded", String(open));
}

function applyIdentity(next) {
  state = { ...state, ...next, email: next.authenticated ? next.email : "", account_id: next.account_id || "" };
  try {
    const previous = sessionStorage.getItem(IDENTITY_STORAGE) || "";
    const current = state.account_id || "";
    if (previous !== current) {
      sessionStorage.setItem(IDENTITY_STORAGE, current);
      window.dispatchEvent(new CustomEvent("comisia-account-changed", { detail: { previous, current } }));
    }
  } catch { /* sesiunile de autentificare nu depind de sessionStorage */ }
  render();
  if (state.authenticated && state.email_verified && returnToPrices) {
    returnToPrices = false;
    $("#navPricing").click(); // legătura din meniu duce la secțiunea de prețuri
  }
  return onChange();
}

function synchronize(user, force = false) {
  syncing = syncing.catch(() => {}).then(async () => {
    if (auth && (auth.currentUser?.uid || "") !== (user?.uid || "")) return;
    if (!user) {
      if (state.authenticated && !deleting) await request("/logout", {});
      lastToken = "";
      await applyIdentity({ authenticated: false });
      return;
    }
    const idToken = await user.getIdToken(force);
    if (auth?.currentUser?.uid !== user.uid) return;
    if (!force && idToken === lastToken && state.authenticated) return;
    const result = await request("/session", { id_token: idToken });
    lastToken = idToken;
    await applyIdentity(result);
  });
  return syncing;
}

export async function ensureAccountSession() {
  if (auth?.currentUser) await synchronize(auth.currentUser);
}

export function openAccount(message = "", prices = false) {
  if (!state.enabled) return;
  returnToPrices = prices;
  notice(message);
  $("#navAccount").click();
}

function errorText(error) {
  const messages = {
    "auth/invalid-credential": "Adresa de e-mail sau parola este incorectă.",
    "auth/wrong-password": "Adresa de e-mail sau parola este incorectă.",
    "auth/user-not-found": "Adresa de e-mail sau parola este incorectă.",
    "auth/email-already-in-use": "Această adresă are deja un cont. Autentificați-vă sau resetați parola.",
    "auth/weak-password": "Alegeți o parolă de cel puțin șase caractere.",
    "auth/invalid-email": "Introduceți o adresă de e-mail validă.",
    "auth/popup-blocked": "Browserul a blocat fereastra Google. Permiteți deschiderea ei și încercați din nou.",
    "auth/popup-closed-by-user": "Autentificarea Google a fost închisă.",
    "auth/account-exists-with-different-credential": "Autentificați-vă prin metoda folosită inițial pentru acest cont.",
    "auth/too-many-requests": "Prea multe încercări. Încercați mai târziu.",
    "auth/network-request-failed": "Conexiunea a fost întreruptă. Încercați din nou.",
    "auth/user-disabled": "Acest cont nu mai este disponibil.",
  };
  return messages[error.code] || (error.code ? "Autentificarea nu a reușit. Încercați din nou." : error.message);
}

let busy = false;
async function perform(operation) {
  if (busy || !sdk) return;
  busy = true;
  const buttons = $("#account").querySelectorAll("button");
  buttons.forEach((button) => { button.disabled = true; });
  notice("Se procesează…");
  try { await operation(); }
  catch (error) { notice(errorText(error)); }
  finally {
    busy = false;
    buttons.forEach((button) => { button.disabled = false; });
  }
}

function setupControls() {
  const actionSettings = { url: `${location.origin.replace("127.0.0.1", "localhost")}/#cont` };
  $("#accountGoogle").addEventListener("click", () => perform(async () => {
    const result = await sdk.signInWithPopup(auth, new sdk.GoogleAuthProvider());
    await synchronize(result.user);
    notice("");
  }));
  $("#accountForm").addEventListener("submit", (event) => {
    event.preventDefault();
    perform(async () => {
      const email = $("#accountEmail").value.trim();
      const password = $("#accountPassword").value;
      const result = creating ? await sdk.createUserWithEmailAndPassword(auth, email, password)
        : await sdk.signInWithEmailAndPassword(auth, email, password);
      $("#accountPassword").value = "";
      await synchronize(result.user);
      if (creating) {
        try { await sdk.sendEmailVerification(result.user, actionSettings); notice("V-am trimis un e-mail pentru confirmarea adresei."); }
        catch { notice("Contul a fost creat. Retrimiteți e-mailul de confirmare din cont."); }
      } else notice("");
      creating = false;
      render();
    });
  });
  $("#accountToggle").addEventListener("click", () => { creating = !creating; notice(""); render(); });
  $("#accountReset").addEventListener("click", () => {
    if (!$("#accountEmail").reportValidity()) return;
    perform(async () => {
      try { await sdk.sendPasswordResetEmail(auth, $("#accountEmail").value.trim(), actionSettings); }
      catch (error) { if (error.code !== "auth/user-not-found") throw error; }
      notice("Dacă există un cont cu această adresă, veți primi un e-mail pentru resetarea parolei.");
    });
  });
  $("#accountResend").addEventListener("click", () => perform(async () => {
    await sdk.sendEmailVerification(auth.currentUser, actionSettings);
    notice("V-am trimis un nou e-mail de confirmare.");
  }));
  $("#accountVerified").addEventListener("click", () => perform(async () => {
    await sdk.reload(auth.currentUser);
    await synchronize(auth.currentUser, true);
    notice(state.email_verified ? "Adresa de e-mail este confirmată." : "Adresa nu este încă confirmată. Verificați mesajul primit prin e-mail.");
  }));
  $("#accountLogout").addEventListener("click", () => perform(async () => {
    returnToPrices = false;
    await request("/logout", {});
    await sdk.signOut(auth);
    await synchronize(null);
    notice("Ați ieșit din cont.");
  }));
  $("#accountDelete").addEventListener("click", () => {
    showDelete($("#accountDeleteConfirm").hidden);
    if (!$("#accountDeleteConfirm").hidden) $("#accountDeleteCancel").focus();
  });
  $("#accountDeleteCancel").addEventListener("click", () => { showDelete(false); $("#accountDelete").focus(); });
  $("#accountDeleteYes").addEventListener("click", () => perform(async () => {
    // Întâi Firebase: dacă cere o autentificare recentă, nu s-a șters nimic.
    deleting = true;
    try { await sdk.deleteUser(auth.currentUser); }
    catch (error) {
      deleting = false;
      if (error.code !== "auth/requires-recent-login") throw error;
      notice("Din motive de siguranță, ieșiți din cont, autentificați-vă din nou, apoi ștergeți contul.");
      return;
    }
    returnToPrices = false;
    try { await request("/delete", { confirm: true }); }
    catch {
      notice("Autentificarea a fost ștearsă, dar datele contului nu. Scrieți-ne la dorian@memento-media.eu și le ștergem.");
      return;
    } finally { deleting = false; }
    lastToken = "";
    showDelete(false);
    await applyIdentity({ authenticated: false });
    notice("Contul a fost șters.");
  }));
  $("#accountSubmit").disabled = false;
}

export async function setupAccount(changed) {
  onChange = changed;
  try {
    state = await request();
    if (!state.enabled) { render(); return; }
    render();
    notice("Se pregătește autentificarea…");
    const [{ initializeApp }, firebaseAuth] = await Promise.race([
      Promise.all([import(`${SDK}firebase-app.js`), import(`${SDK}firebase-auth.js`)]),
      new Promise((_, reject) => setTimeout(() => reject(new Error("Autentificarea nu este disponibilă momentan. Reîncărcați pagina.")), 15000)),
    ]);
    sdk = firebaseAuth;
    auth = sdk.getAuth(initializeApp(state.firebase));
    auth.languageCode = "ro";
    setupControls();
    render();
    const first = new Promise((resolve) => sdk.onIdTokenChanged(auth, (user) => {
      synchronize(user).then(() => { if (!busy) notice(""); }).catch((error) => {
        notice(errorText(error));
        if (!user) applyIdentity({ authenticated: false });
      }).finally(resolve);
    }));
    await Promise.race([first, new Promise((resolve) => setTimeout(resolve, 15000))]);
    // Firebase reînnoiește tokenurile în timpul utilizării; revenirea la o filă
    // inactivă trebuie să reînnoiască și sesiunea HTTP.
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden) ensureAccountSession().catch((error) => notice(errorText(error)));
    });
  } catch (error) {
    render();
    notice(errorText(error));
  }
}
