"use client";

import { useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";

import {
  authService,
  getAuthErrorMessage,
  getDashboardRouteForRoles,
  saveAuthSession,
} from "@/services/auth-service";

const roles = [
  { label: "Manager", username: "rohan.wijesinghe", href: "/dashboard" },
  { label: "Technician", username: "kasun.perera", href: "/technician-my-day-mobile" },
  { label: "Front Desk", username: "dilani.mendis", href: "/front-desk-dashboard" },
];

const steps = [
  { label: "Received", icon: "smartphone", box: "bg-white text-[#003D5B] shadow-md" },
  { label: "Repair", icon: "build", box: "border border-white/25 bg-[#004E75] text-white" },
  { label: "Parts", icon: "inventory_2", box: "border border-white/25 bg-[#015D8B] text-white" },
  { label: "Handover", icon: "verified", box: "border border-white/25 bg-[#016CA2] text-white" },
];

const fonts = [
  "https://fonts.googleapis.com/css2?family=Afacad+Flux:wght@600;700&display=swap",
  "https://fonts.googleapis.com/css2?family=Instrument+Sans:wght@400;500;600&display=swap",
  "https://fonts.googleapis.com/css2?family=Source+Code+Pro:wght@500&display=swap",
  "https://fonts.googleapis.com/css2?family=Material+Symbols+Outlined:opsz,wght,FILL,GRAD@20..48,100..700,0..1,-50..200&display=block",
];

const heading = "font-['Afacad_Flux',sans-serif]";
const label = "text-[12px] font-semibold leading-4 tracking-[0.2px]";
const input =
  "min-h-[46px] w-full rounded-[10px] border border-[#CBD5E1] bg-white py-2.5 pl-11 pr-4 text-[14px] text-[#0F172A] shadow-[0_1px_2px_rgba(15,23,42,0.04)] transition-all duration-150 placeholder:text-[#94A3B8] hover:border-[#94A3B8] focus:border-[#005F8D] focus:outline-none focus:ring-4 focus:ring-[#0284C7]/15";

function Icon({ name, size, className = "" }: { name: string; size: number; className?: string }) {
  return (
    <span
      aria-hidden="true"
      className={`material-symbols-outlined shrink-0 overflow-hidden ${className}`}
      style={{ fontSize: size, width: size, height: size, lineHeight: 1 }}
    >
      {name}
    </span>
  );
}

export default function LoginPage() {
  const router = useRouter();
  const [username, setUsername] = useState("rohan.wijesinghe");
  const [selected, setSelected] = useState("rohan.wijesinghe");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSignIn(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const trimmedUsername = username.trim();
    if (!trimmedUsername || !password) {
      setError("Please enter both your staff username (or email) and password.");
      return;
    }

    setError(null);
    setSubmitting(true);
    try {
      const session = await authService.login({
        username: trimmedUsername,
        password,
      });
      saveAuthSession(session);
      router.push(getDashboardRouteForRoles(session.user.roles));
    } catch (err) {
      setError(getAuthErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="grid min-h-screen grid-cols-1 bg-[#F8FAFC] font-['Instrument_Sans',sans-serif] text-[#0F172A] antialiased lg:grid-cols-12">
      {fonts.map((href) => (
        <link key={href} rel="stylesheet" href={href} precedence="default" />
      ))}

      <section
        className="relative flex flex-col justify-between gap-8 overflow-hidden p-8 text-white lg:col-span-7 lg:p-10"
        style={{ background: "linear-gradient(135deg, #003D5B 0%, #0284C7 100%)" }}
      >
        <svg className="pointer-events-none absolute inset-0 h-full w-full" viewBox="0 0 800 1024" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
          <polygon points="480,-80 860,-80 560,520 180,520" fill="#FFFFFF" fillOpacity="0.06" />
          <polygon points="-120,380 280,180 420,460 20,660" fill="#FFFFFF" fillOpacity="0.04" />
          <polygon points="340,560 880,290 880,760 440,980" fill="#FFFFFF" fillOpacity="0.07" />
          <line x1="120" y1="0" x2="620" y2="1024" stroke="#FFFFFF" strokeOpacity="0.08" strokeWidth="1.5" />
          <line x1="360" y1="-40" x2="860" y2="984" stroke="#FFFFFF" strokeOpacity="0.05" strokeWidth="1.5" />
        </svg>

        <div className="relative flex items-center gap-2">
          <div className="flex h-10 w-10 items-center justify-center rounded-[8px] border border-white/25 bg-white/15">
            <Icon name="build_circle" size={18} />
          </div>
          <div className="flex flex-col">
            <span className={`${heading} text-[18px] font-semibold leading-tight`}>Silverline</span>
            <span className="text-[12px] leading-[18px] text-[#E0F2FE]">ServiceFlow</span>
          </div>
        </div>

        <div className="relative flex max-w-xl flex-col gap-8">
          <div className="flex flex-col gap-2">
            <h1 className={`${heading} text-balance text-[36px] font-bold leading-[42px] tracking-[-0.5px]`}>
              From drop-off to handover, every part accounted for.
            </h1>
            <p className="text-pretty text-[15px] leading-[22px] text-[#E0F2FE]">
              In-shop repairs, field visits, and technician parts custody in one calm, connected workspace.
            </p>
          </div>

          <div className="relative">
            <div className="absolute left-12 right-12 top-6 h-[1.5px] bg-white/30" aria-hidden="true" />
            <div className="relative grid grid-cols-4 gap-2">
              {steps.map((step) => (
                <div key={step.label} className="flex flex-col items-center gap-2 text-center">
                  <div className={`flex h-12 w-12 items-center justify-center rounded-[12px] ${step.box}`}>
                    <Icon name={step.icon} size={18} />
                  </div>
                  <span className={label}>{step.label}</span>
                </div>
              ))}
            </div>
          </div>

          <div className="flex items-center justify-between gap-4 rounded-[12px] bg-white p-4 text-[#0F172A] shadow-xl">
            <div className="flex flex-col gap-1">
              <div className="flex items-center gap-2">
                <span className="font-['Source_Code_Pro',monospace] text-[13px] font-medium text-[#0369A1]">SL-JOB00009</span>
                <span className={`${label} rounded-full bg-[#E0F2FE] px-2 py-1 text-[#075985]`}>Diagnosing</span>
              </div>
              <p className="text-[14px] leading-5 text-[#475569]">Display adhesive · issued 2, used 1, with Kasun P. 1</p>
            </div>
            <Icon name="arrow_forward" size={22} className="text-[#0369A1]" />
          </div>
        </div>

        <p className="relative text-[12px] leading-[18px] text-[#E0F2FE]">
          © 2026 Silverline ServiceFlow · Head Office &amp; Regional Branches
        </p>
      </section>

      <main className="flex items-center justify-center p-8 lg:col-span-5 lg:p-10">
        <div className="flex w-full max-w-sm flex-col gap-6">
          <header className="flex flex-col gap-1">
            <h2 className={`${heading} text-[28px] font-semibold leading-[34px]`}>Sign in</h2>
            <p className="text-[14px] leading-5 text-[#475569]">Use your staff account credentials.</p>
          </header>

          <div className="flex flex-col gap-2">
            <span className={label}>Quick demo access</span>
            <div className="grid grid-cols-3 gap-2" role="group" aria-label="Quick demo access roles">
              {roles.map((role) => (
                <button
                  key={role.username}
                  type="button"
                  aria-pressed={selected === role.username}
                  onClick={() => {
                    setUsername(role.username);
                    setSelected(role.username);
                  }}
                  className={`${label} min-h-[36px] cursor-pointer rounded-full border px-2 py-1 ${
                    selected === role.username
                      ? "border-[#0369A1] bg-[#E0F2FE] text-[#0369A1]"
                      : "border-[#CBD5E1] bg-white hover:bg-[#EDF4FA]"
                  }`}
                >
                  {role.label}
                </button>
              ))}
            </div>
          </div>

          <form className="flex flex-col gap-5" onSubmit={handleSignIn}>
            {error ? (
              <div
                role="alert"
                className="flex items-start gap-2 rounded-[10px] border border-[#FECACA] bg-[#FEE2E2] px-3.5 py-2.5 text-[13px] text-[#7F1D1D]"
              >
                <Icon name="error" size={18} className="mt-0.5 text-[#DC2626]" />
                <span>{error}</span>
              </div>
            ) : null}

            <div className="flex flex-col gap-1.5">
              <label htmlFor="username" className={`${label} text-[#334155]`}>
                Staff username
              </label>
              <div className="group relative flex items-center">
                <Icon
                  name="person"
                  size={19}
                  className="pointer-events-none absolute left-3.5 text-[#64748B] transition-colors group-focus-within:text-[#005F8D]"
                />
                <input
                  id="username"
                  type="text"
                  autoComplete="username"
                  placeholder="Enter your staff username or email"
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  disabled={submitting}
                  className={input}
                />
              </div>
            </div>

            <div className="flex flex-col gap-1.5">
              <label htmlFor="password" className={`${label} text-[#334155]`}>
                Password
              </label>
              <div className="group relative flex items-center">
                <Icon
                  name="lock"
                  size={19}
                  className="pointer-events-none absolute left-3.5 text-[#64748B] transition-colors group-focus-within:text-[#005F8D]"
                />
                <input
                  id="password"
                  type={showPassword ? "text" : "password"}
                  autoComplete="current-password"
                  placeholder="Enter your password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  disabled={submitting}
                  className={`${input} pr-11`}
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  className="absolute right-2.5 flex h-8 w-8 cursor-pointer items-center justify-center rounded-md text-[#64748B] transition-colors hover:bg-[#F1F5F9] hover:text-[#0F172A]"
                >
                  <Icon name={showPassword ? "visibility_off" : "visibility"} size={18} />
                </button>
              </div>
              <div className="mt-1 flex justify-end">
                <a href="#reset" className={`${label} text-[#0369A1] hover:text-[#005F8D] hover:underline`}>
                  Forgot password?
                </a>
              </div>
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="mt-1 inline-flex min-h-[46px] cursor-pointer items-center justify-center gap-2 rounded-[10px] bg-[#005F8D] px-4 py-2.5 text-[14px] font-semibold text-white shadow-sm transition-colors hover:bg-[#004B70] focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-[#0284C7]/25 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {submitting ? "Signing in..." : "Sign in"}
            </button>
          </form>
        </div>
      </main>
    </div>
  );
}