// scripts/access.js

// The device key: typed into the dialog, kept in this browser alone and handed to the backend,
// which holds it for its run and never writes it to a file.
// Every status reports access as `auth`: a key of `ACCESS`,
// or `null` for a map without a key register.

const KEY_STORE = "modra.key";

// What each access state shows: the toolbar's glyph, and one line for its tooltip and the dialog
const ACCESS = {
  missing: { icon: "🔒", text: "Locked: no key yet" },
  refused: { icon: "🔒", text: "Locked: the device refused the key" },
  locked:  { icon: "🔒", text: "Locked: the key goes out once the device answers" },
  open:    { icon: "🔓", text: "Unlocked" },
};

const Access = (() => {
  // The key this browser keeps, `null` when it keeps none
  function _saved() {
    try { return localStorage.getItem(KEY_STORE); }
    catch(e) { return null; } // storage disabled: the key lasts as long as the backend holds it
  }

  // The dialog shown or hidden, its field empty unless `text` comes back to it
  function _show(on, text = "") {
    S.keyPrompt = on;
    S.keyInput = text;
  }

  /**
   * The backend's word on access, as any status carries it.
   * A backend without a key gets the kept one again, since it forgets it on every start;
   * the dialog opens once each time a key is wanted, so a dismissed one stays closed,
   * and one already open keeps what is typed in it.
   * @param {string|null} auth  a key of `ACCESS`, `null` for a map without a key register
   */
  function apply(auth) {
    if(auth === S.auth) return;
    S.auth = auth;
    const key = _saved();
    // Fire-and-forget: the answer is a status, applied as any other
    if(auth === "missing" && key) API.set_key(key).then(applyStatus);
    else if((auth === "missing" || auth === "refused") && !S.keyPrompt) _show(true);
    render();
  }

  /** The dialog, from the toolbar, whatever the access. */
  function open() { _show(true); render(); }

  /** The dialog closed, nothing sent. */
  function close() { _show(false); render(); }

  /**
   * A key from the dialog, sent to the backend and kept here once the backend reads it.
   * The dialog closes at once; a key the backend cannot read brings it back,
   * the key in its field and the reason in a toast.
   * @param {string} text  the key as typed
   */
  async function submit(text) {
    const key = text.trim();
    // Closed inside the event that sends, where a render goes through.
    // One after the wait parks behind the caret in the field,
    // and the dialog would stay on screen with its key already taken.
    close();
    const res = await API.set_key(key);
    if(!res || res.error) {
      alert.err(res ? res.error : "Key not sent: the backend does not answer");
      _show(true, text);
      render();
      return;
    }
    try { localStorage.setItem(KEY_STORE, key); }
    catch(e) { /* storage disabled: the key holds until the backend starts again */ }
    applyStatus(res);
    render();
  }

  return { apply, open, close, submit };
})();
