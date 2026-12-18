// .tests/access.test.mjs

// The device key: the operator types it once, the page keeps it, the backend holds it per run.
// A backend started again has forgotten it, so the page hands the kept key back unasked.
// The dialog is for a key nobody has yet, or one the device refused, and opens once each time:
// a dialog that comes back with every poll is one nobody can close.
// A key the backend cannot read is never kept, or every start would send it again.
// The toolbar's lock shows the access, and only on a map with a key register.
// The page is rebuilt whole, and a rebuild waits while a caret stands in a field:
// so the dialog closes inside the keystroke or click that sends the key,
// and a poll leaves the page alone while a key is typed.

import { createApp, createStorage, LOGIC, ok, eq, settle, done } from "./harness.mjs";

const KEY = "0x12345678"; // made up: no device's key belongs in the repo
const BAD = "nope";

// The page over a backend that takes any key but `BAD`, as `api.py` takes a number
function boot(storage = createStorage()) {
  const sent = [];
  const app = createApp({ storage, globals: {
    API: {
      set_key: async (key) => {
        sent.push(key);
        if(key === BAD) return { error: "Key not a number: type it decimal or 0x hex" };
        return { connected: false, serial_open: false, auth: "locked" };
      },
    },
  } });
  return { app, sent, storage, ...app.load(LOGIC, ["S", "Access", "applyStatus"]) };
}

// Every node of a view the stand-in `JSX` built, depth first
function* nodes(node) {
  if(!node || typeof node !== "object") return;
  yield node;
  for(const child of node.children) yield* nodes(child);
}

// What a node shows as text, its children's included
const text = (node) => [...nodes(node)]
  .flatMap(n => n.children.filter(c => typeof c === "string")).join("");

//------------------------------------------------------------------------------------- First start

{
  const { app, sent, storage, S, Access, applyStatus } = boot();
  applyStatus({ connected: false, auth: "missing" });
  ok("a map with a key register and no key anywhere opens the dialog", S.keyPrompt);
  eq("and sends nothing on its own", sent, []);
  Access.close();
  applyStatus({ connected: false, auth: "missing" });
  ok("the same word again, once the dialog is closed, opens nothing", !S.keyPrompt);

  Access.open();
  S.keyInput = BAD;
  const answer = Access.submit(S.keyInput);
  ok("a key sent closes the dialog at once, before any answer", !S.keyPrompt);
  await answer;
  ok("a key the backend cannot read comes back in the dialog", S.keyPrompt && S.keyInput === BAD);
  eq("and is not kept", storage.getItem("modra.key"), null);
  ok("and says why", app.toasts.some(([kind, line]) => kind === "err" && line.startsWith("Key")));

  await Access.submit(` ${KEY} `);
  eq("a key it reads is kept, without the spaces around it", storage.getItem("modra.key"), KEY);
  ok("and leaves the dialog closed, empty", !S.keyPrompt && S.keyInput === "");
  eq("and the access is the backend's", S.auth, "locked");
}

//----------------------------------------------------------------------------------- Started again

{
  const storage = createStorage();
  storage.setItem("modra.key", KEY);
  const { sent, S, Access, applyStatus } = boot(storage);
  applyStatus({ connected: false, auth: "missing" });
  await settle();
  eq("a backend started again gets the kept key unasked", sent, [KEY]);
  ok("and no dialog opens", !S.keyPrompt);
  eq("and the access is the backend's answer", S.auth, "locked");

  applyStatus({ connected: true, auth: "open" });
  applyStatus({ connected: true });
  eq("a status without a word on access leaves it", S.auth, "open");

  applyStatus({ connected: true, auth: "refused" });
  ok("a refused key opens the dialog, kept key or not", S.keyPrompt);
  eq("and nothing goes out again", sent, [KEY]);

  applyStatus({ connected: true, auth: "locked" });
  S.keyInput = "0x12";
  applyStatus({ connected: true, auth: "refused" });
  eq("a refusal that finds the dialog open leaves what is typed in it", S.keyInput, "0x12");
}

//------------------------------------------------------------------------------------- Without one

{
  const { sent, S, applyStatus } = boot();
  applyStatus({ connected: true, auth: null });
  ok("a map without a key register asks for nothing", !S.keyPrompt && S.auth === null);
  eq("and sends nothing", sent, []);
}

//------------------------------------------------------------------------------------------- Views

{
  const sent = [];
  const app = createApp({ globals: {
    ZOOM: { enabled: false },
    API: { set_key: async (key) => { sent.push(key); return { auth: "locked" }; } },
  } });
  const files = [...LOGIC, "scripts/KeyDialog.jsx", "scripts/Toolbar.jsx"];
  const { S, Access, Toolbar, KeyDialog } = app.load(files,
    ["S", "Access", "Toolbar", "KeyDialog"]);
  const lock = () => [...nodes(Toolbar())]
    .find(n => n.tag === "button" && n.props.onClick === Access.open);
  ok("a map without a key register has no lock in the toolbar", !lock());
  S.auth = "missing";
  eq("a key wanted shows the closed lock", text(lock()), "🔒");
  S.auth = "open";
  eq("an unlocked device the open one", text(lock()), "🔓");
  eq("with its state for a tooltip", lock().props.title, "Unlocked");

  S.auth = "refused";
  S.keyInput = "0x12";
  const dialog = KeyDialog();
  ok("the dialog says why it asks", text(dialog).includes("Locked: the device refused the key"));
  eq("and holds what was typed across a rebuild",
    [...nodes(dialog)].find(n => n.tag === "input").props.value, "0x12");

  // A form's submit is a click's default action: the rebuild that click lets through cuts it off
  ok("and sends from handlers of its own, never a form",
    ![...nodes(dialog)].some(n => n.tag === "form"));
  Access.open();
  S.keyInput = KEY;
  [...nodes(KeyDialog())].find(n => n.tag === "input").props.onKeyDown?.({ key: "Enter" });
  await settle();
  eq("Enter in the field sends the key", sent, [KEY]);
  Access.open();
  S.keyInput = KEY;
  [...nodes(KeyDialog())].find(n => n.tag === "button" && text(n) === "Unlock").props.onClick?.();
  await settle();
  eq("and so does Unlock", sent, [KEY, KEY]);
}

//------------------------------------------------------------------------------------ While typing

{
  const heard = {}; // event type → the page's listeners for it
  let renders = 0;
  let speed = 0; // another value at every read
  const app = createApp({ globals: {
    render: () => { renders++; },
    document: {
      addEventListener: (type, fn) => { (heard[type] ??= []).push(fn); },
      querySelector: () => null,
    },
    API: { read: async () => ({ connected: true, data: { "Feedback:Speed": ++speed } }) },
  } });
  const { S, poll } = app.load(LOGIC, ["S", "poll"]);
  S.connected = true;
  await poll();
  eq("a poll that brings new values redraws the page", renders, 1);

  // The dialog's field: an input whose one ancestor with a class is `.rb-key`
  const inKey = (selector) => selector.split(",").some(s => s.trim() === ".rb-key");
  const field = { tagName: "INPUT", closest: (selector) => inKey(selector) ? {} : null };
  for(const fn of heard.focusin) fn({ target: field });
  await poll();
  eq("but leaves it alone while the caret stands in the key field", renders, 1);
}

done();
