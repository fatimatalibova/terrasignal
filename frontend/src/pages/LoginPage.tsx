import React, { useState } from "react";
import { Compass, Lock, ShieldCheck } from "lucide-react";
import { useWorkspace } from "../context/WorkspaceContext";

export function LoginPage() {
  const { login, register, systemStatus } = useWorkspace();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [organization, setOrganization] = useState("Urban Climate Lab");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      if (mode === "login") {
        await login(email, password);
      } else {
        await register({ email, full_name: fullName, password, organization });
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed");
    } finally {
      setSubmitting(false);
    }
  };

  const handlePilotSignIn = async () => {
    setError(null);
    setSubmitting(true);
    try {
      await login("analyst@terrasignal.org", "TerraSignal2026!");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Pilot sign-in failed");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-navy-950 px-4 py-12">
      <div className="w-full max-w-md space-y-6">
        <div className="text-center">
          <div className="mx-auto mb-3 flex h-12 w-12 items-center justify-center rounded-xl bg-teal-500/15 text-teal-400 ring-1 ring-teal-500/40">
            <Compass className="h-6 w-6" />
          </div>
          <h1 className="text-2xl font-bold tracking-tight text-white">TERRASIGNAL</h1>
          <p className="mt-1 text-sm text-slate-400">
            Urban Heat Risk Intelligence & Climate Adaptation Platform
          </p>
        </div>

        <div className="ts-card p-6">
          <div className="mb-5 flex rounded-lg bg-navy-950 p-1">
            <button
              type="button"
              onClick={() => setMode("login")}
              className={`flex-1 rounded-md py-1.5 text-xs font-medium transition ${
                mode === "login" ? "bg-navy-800 text-white" : "text-slate-400 hover:text-slate-200"
              }`}
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={() => setMode("register")}
              className={`flex-1 rounded-md py-1.5 text-xs font-medium transition ${
                mode === "register"
                  ? "bg-navy-800 text-white"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              Create Account
            </button>
          </div>

          {error && (
            <div className="mb-4 rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-200">
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            {mode === "register" && (
              <>
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-300">Full Name</label>
                  <input
                    className="ts-input"
                    required
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    placeholder="Dr. Elena Vance"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-300">
                    Organization
                  </label>
                  <input
                    className="ts-input"
                    value={organization}
                    onChange={(e) => setOrganization(e.target.value)}
                    placeholder="Municipal Resilience Office"
                  />
                </div>
              </>
            )}

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">Email</label>
              <input
                type="email"
                className="ts-input"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="analyst@terrasignal.org"
              />
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">Password</label>
              <input
                type="password"
                className="ts-input"
                required
                minLength={8}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••••••••"
              />
            </div>

            <button type="submit" disabled={submitting} className="ts-btn-primary w-full">
              <Lock className="h-4 w-4" />
              {submitting ? "Authenticating..." : mode === "login" ? "Sign In" : "Register"}
            </button>
          </form>

          {systemStatus?.data_mode === "sample_pilot" && (
            <div className="mt-5 border-t border-slate-800 pt-4">
              <button
                type="button"
                disabled={submitting}
                onClick={handlePilotSignIn}
                className="ts-btn-secondary w-full"
              >
                <ShieldCheck className="h-4 w-4 text-teal-400" />
                Enter Sample Pilot Workspace (Madrid Centro-Sur)
              </button>
              <p className="mt-2 text-center text-[11px] text-slate-500">
                Sample Pilot mode executes the full USGS/Sentinel-2/ERA5/WorldPop/OSM pipeline on
                local pilot files.
              </p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
