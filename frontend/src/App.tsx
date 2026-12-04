import { useEffect, useState } from "react";
import { ArrowUpRight } from "lucide-react";
import { toast } from "sonner";

import { DEMO, GITHUB_URL, api, errText, type Account, type Me } from "@/api";
import { AuthScreen, ResetScreen } from "@/components/hunt/auth";
import { HuntDashboard } from "@/components/hunt/hunt-dashboard";
import { Wizard } from "@/components/hunt/wizard";
import { ThemeToggle } from "@/components/hunt/theme-toggle";

function DemoBanner() {
  return (
    <div className="hx-demo" role="note">
      <span><strong>Demo</strong> · sample data, nothing is searched, stored or sent.</span>
      <a href={GITHUB_URL} target="_blank" rel="noreferrer">Get Hunt on GitHub <ArrowUpRight size={12} /></a>
    </div>
  );
}

function Screen() {
  const [me, setMe] = useState<Me | null>(null);
  const [error, setError] = useState("");
  const resetToken = window.location.pathname === "/reset" ? new URLSearchParams(window.location.search).get("token") : null;

  const load = () => api.me().then(setMe).catch((e) => setError(errText(e)));
  useEffect(() => { void load(); }, []);

  const setAccount = (a: Account) => setMe((m) => (m ? { ...m, user: a } : m));
  const logout = async () => {
    try { await api.logout(); } catch (e) { toast.error(errText(e)); }
    setMe((m) => (m ? { ...m, user: null } : m));
  };

  if (error) return <div className="hx-center"><p className="hx-result is-bad">Can't reach the server: {error}</p></div>;
  if (!me) return <div className="hx-center"><p className="hx-help">Loading…</p></div>;
  const corner = <ThemeToggle className="hx-corner-toggle" />;
  if (resetToken && !me.user) return <>{corner}<ResetScreen token={resetToken} onDone={setAccount} /></>;
  if (!me.user) return <>{corner}<AuthScreen canSignup={me.signup} onDone={setAccount} /></>;
  if (!me.user.onboarded) {
    return <>{corner}<Wizard me={me} account={me.user} setAccount={setAccount} onFinish={load} onLogout={logout} /></>;
  }
  return <HuntDashboard me={me} account={me.user} setAccount={setAccount} onLogout={logout} />;
}

export default function App() {
  return <>{DEMO ? <DemoBanner /> : null}<Screen /></>;
}
