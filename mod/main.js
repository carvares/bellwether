// Starts the Bellwether widget when a key opens this mod (`mod.open:bellwether` in keys.json). It shows nothing:
// it runs the start script, tells the result in a notification and closes its own overlay.
import { View, div } from "gpui-kit";
import { appHome, checking, closeOverlay, exec, notify, props } from "herdr";

export default class BellwetherStart extends View {
  init() {
    // `herdr-app check` runs init() too. A check must not start the widget.
    if (checking()) return;
    // start.sh in this folder is a link to scripts/start.sh of the repository. It returns at once.
    // A second start does not open a second widget.
    exec(`${appHome()}/mods/bellwether/start.sh`, [])
      .then((result) => {
        if (result.code === 0) notify({ title: "Bellwether started", level: "success" });
        else this.failed(`start.sh ended with exit code ${result.code}. See start.log in the Bellwether log folder.`);
      })
      .catch(() => this.failed("start.sh did not run. Make the mod link again from the repository folder."))
      // The overlay closes last: the app stops the work of a mod when its overlay goes.
      .finally(() => {
        const overlay = props()?.overlay;
        if (overlay) closeOverlay(overlay);
      });
  }

  failed(body) {
    console.log(`bellwether: ${body}`);
    notify({ title: "Bellwether did not start", body, level: "error" });
  }

  render() {
    return div();
  }
}
