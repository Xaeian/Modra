// scripts/KeyDialog.jsx

// The device key, asked for over the whole window when `Access` says so.
// A click beside the box closes it, as Cancel does.
// Enter and Unlock send from handlers of their own, with no `<form>` around them:
// a submit is the default action of a click,
// and the rebuild that click lets through takes the form off the page first.

const KeyDialog = () => (
  <div class="rb-key" onClick={(e) => { if(e.target === e.currentTarget) Access.close(); }}>
    <div class="rb-key-box">
      <b>🔒 Device key</b>
      <p>{ACCESS[S.auth]?.text}</p>
      <p>Modra keeps the key on this computer.</p>
      <input class="rb-cfg-input" type="text" value={S.keyInput}
        placeholder="decimal or 0x hex" spellcheck="false" autocomplete="off"
        ref={(el) => requestAnimationFrame(() => el.focus())}
        onInput={(e) => { S.keyInput = e.target.value; }}
        onKeyDown={(e) => { if(e.key === "Enter") Access.submit(S.keyInput); }} />
      <div class="rb-key-row">
        <button class="rb-tbtn" onClick={Access.close}>Cancel</button>
        <button class="rb-tbtn active" onClick={() => Access.submit(S.keyInput)}>Unlock</button>
      </div>
    </div>
  </div>
);
