import { useEffect, useState } from "react";
import { Copy, Puzzle, Smartphone } from "lucide-react";
import { toast } from "sonner";

import { api, errText, type ExtInfo } from "@/api";

/** Settings: connect the "Save to Hunt" browser extension and set its daily limit. */
export function ExtensionPanel() {
  const [info, setInfo] = useState<ExtInfo | null>(null);
  const [token, setToken] = useState("");
  useEffect(() => { api.extInfo().then(setInfo).catch(() => undefined); }, []);

  const create = async () => {
    if (info?.has_token && !window.confirm("A new token replaces the old one: the extension must be reconnected. Continue?")) return;
    try { setToken((await api.extToken()).token); setInfo(await api.extInfo()); } catch (e) { toast.error(errText(e)); }
  };
  const revoke = async () => { try { await api.extRevoke(); setToken(""); setInfo(await api.extInfo()); toast("Extension disconnected"); } catch (e) { toast.error(errText(e)); } };
  const cap = async (n: number) => { try { setInfo(await api.extCap(n)); } catch (e) { toast.error(errText(e)); } };

  return (
    <>
      <div className="hx-panel">
        <h2><Puzzle size={15} /> Browser extension (optional)</h2>
        <p className="hx-help">“Save to Hunt” saves the person or company on the page you're looking at (a LinkedIn profile, a company site, a team page)
          when you click it. It never visits pages by itself, so it can't trip LinkedIn's limits. Install steps are in the README (folder <code>extension/</code>).</p>
        <div className="hx-row">
          <span className="hx-help">Daily limit:</span>
          {(info?.caps ?? [25, 50, 100]).map((n) => (
            <button key={n} type="button" className={`fd-chipbtn${info?.cap === n ? " is-on" : ""}`} onClick={() => cap(n)}>{n} saves</button>
          ))}
          <span className="hx-help">{info ? `${info.used_today} used today` : ""}</span>
        </div>
        {token ? (
          <div className="fd-alert">
            <strong>Your token</strong> (shown once). Paste it into the extension with this Hunt address: <code>{window.location.origin}</code>
            <div className="fd-inline"><code style={{ wordBreak: "break-all" }}>{token}</code>
              <button type="button" className="fd-ghost" onClick={() => { void navigator.clipboard.writeText(token); toast.success("Copied"); }}><Copy size={12} /> Copy</button></div>
          </div>
        ) : null}
        <div className="hx-row">
          <button type="button" className="fd-ghost" onClick={create}>{info?.has_token ? "Replace token" : "Create token"}</button>
          {info?.has_token ? <button type="button" className="fd-ghost" onClick={revoke}>Disconnect extension</button> : null}
        </div>
      </div>
      <div className="hx-panel">
        <h2><Smartphone size={15} /> Use Hunt on your phone</h2>
        <p className="hx-help">Your computer runs Hunt; your phone opens it in the browser. Set <code>HOST=0.0.0.0</code> in <code>.env</code>, restart <code>run.bat</code>,
          and open the “On your phone” address it prints (same Wi-Fi), or use Tailscale from anywhere. In the phone's browser menu choose
          <b> Add to Home screen</b> to get an app icon. Full steps are in the README. The apply bot still opens its browser on the computer.</p>
      </div>
    </>
  );
}
