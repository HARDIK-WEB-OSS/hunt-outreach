import { useEffect, useState } from "react";
import { toast } from "sonner";

import { api, errText, type Account, type Me } from "@/api";
import { AuthScreen } from "@/components/hunt/auth";
import { HuntDashboard } from "@/components/hunt/hunt-dashboard";
import { Wizard } from "@/components/hunt/wizard";

export default function App() {
  const [me, setMe] = useState<Me | null>(null);
  const [error, setError] = useState("");

  const load = () => api.me().then(setMe).catch((e) => setError(errText(e)));
  useEffect(() => { void load(); }, []);

  const setAccount = (a: Account) => setMe((m) => (m ? { ...m, user: a } : m));
  const logout = async () => {
    try { await api.logout(); } catch (e) { toast.error(errText(e)); }
    setMe((m) => (m ? { ...m, user: null } : m));
  };

  if (error) return <div className="hx-center"><p className="hx-result is-bad">Can't reach the server: {error}</p></div>;
  if (!me) return <div className="hx-center"><p className="hx-help">Loading…</p></div>;
  if (!me.user) return <AuthScreen canSignup={me.signup} onDone={setAccount} />;
  if (!me.user.onboarded) {
    return <Wizard me={me} account={me.user} setAccount={setAccount} onFinish={load} onLogout={logout} />;
  }
  return <HuntDashboard me={me} account={me.user} setAccount={setAccount} onLogout={logout} />;
}
