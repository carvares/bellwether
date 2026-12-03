// A key opens this mod (`mod.open:bellwether` in keys.json). It stops the Bellwether widget when one runs, else it
// starts one. It shows nothing: it runs the toggle script, tells the result in a notification and closes its overlay.
import { View, div } from "gpui-kit";
import { appHome, checking, closeOverlay, exec, notify, props } from "herdr";

// The word that toggle.sh writes → the title of the notification.
const DONE = { started: "Bellwether started", stopped: "Bellwether stopped" };

export default class BellwetherToggle extends View {
  init() {
    // `herdr-app check` runs init() too. A check must not start or stop the widget.
    if (checking()) return;
    // toggle.sh in this folder is a link to scripts/toggle.sh of the repository. It waits for the end of a widget
    // that it stops; a start returns at once.
    exec(`${appHome()}/mods/bellwether/toggle.sh`, [])
      .then((result) => {
        const title = DONE[result.stdout.trim()];
        if (result.code === 0 && title) notify({ title, level: "success" });
        // The first line that the script wrote tells the reason, without the name of the program at its start.
        else this.failed(result.stderr.trim().split("\n")[0].replace(/^bellwether: /, "") || `toggle.sh ended with exit code ${result.code}.`);
      })
      .catch(() => this.failed("toggle.sh did not run. Make the mod link again from the repository folder."))
      // The overlay closes last: the app stops the work of a mod when its overlay goes.
      .finally(() => {
        const overlay = props()?.overlay;
        if (overlay) closeOverlay(overlay);
      });
  }

  failed(body) {
    console.log(`bellwether: ${body}`);
    notify({ title: "Bellwether: the key did nothing", body, level: "error" });
  }

  render() {
    return div();
  }
}
