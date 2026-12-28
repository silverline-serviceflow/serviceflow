export default function FrontDeskDashboardPage() {
  return (
    <div className="min-h-screen bg-light-surface text-light-on-surface font-body antialiased">
      <div className="min-h-[1024px] flex bg-light-surface">
        <aside className="w-60 shrink-0 min-h-[1024px] bg-light-surface-container-lowest border-r border-light-outline-variant flex flex-col justify-between p-gutter-md">
          <div className="flex flex-col gap-gutter-lg">
            <div className="flex items-center gap-gutter-sm px-gutter-sm py-gutter-xs">
              <div className="w-9 h-9 rounded bg-light-primary text-light-on-primary flex items-center justify-center shrink-0">
                <span className="material-symbols-outlined text-title-lg" aria-hidden="true">
                  build_circle
                </span>
              </div>
              <div className="flex flex-col">
                <span className="font-headline text-title-lg text-light-primary leading-tight">
                  Silverline
                </span>
                <span className="font-body text-body-sm text-light-on-surface-variant">
                  ServiceFlow
                </span>
              </div>
            </div>
            <nav aria-label="Main navigation" className="flex flex-col gap-gutter-xs">
              <a href="/dashboard" aria-current="page" className="flex items-center gap-gutter-sm px-gutter-sm py-gutter-sm rounded bg-light-secondary-container text-light-on-secondary-container transition-colors duration-state-change">
                <span className="material-symbols-outlined text-title-lg" style={{ fontVariationSettings: "'FILL' 1" }} aria-hidden="true">
                  dashboard
                </span>
                <span className="font-label text-label-lg">
                  Dashboard
                </span>
              </a>
              <a href="/customers" className="flex items-center gap-gutter-sm px-gutter-sm py-gutter-sm rounded text-light-on-surface-variant hover:bg-light-surface-container-low hover:text-light-on-surface transition-colors duration-state-change">
                <span className="material-symbols-outlined text-title-lg" aria-hidden="true">
                  group
                </span>
                <span className="font-label text-label-lg">
                  Customers
                </span>
              </a>
              <div className="flex flex-col gap-gutter-xs pt-gutter-sm">
                <div className="flex items-center justify-between px-gutter-sm py-gutter-xs text-light-on-surface-variant">
                  <div className="flex items-center gap-gutter-sm">
                    <span className="material-symbols-outlined text-title-lg" aria-hidden="true">
                      home_repair_service
                    </span>
                    <span className="font-label text-label-md">
                      Repair Center
                    </span>
                  </div>
                  <span className="material-symbols-outlined text-body-md" aria-hidden="true">
                    expand_more
                  </span>
                </div>
                <div className="flex flex-col gap-gutter-xs pl-gutter-lg">
                  <a href="/service-requests" className="px-gutter-sm py-gutter-xs rounded font-body text-body-md text-light-on-surface-variant hover:bg-light-surface-container-low hover:text-light-on-surface transition-colors duration-state-change">
                    <span>
                      Service requests
                    </span>
                  </a>
                  <a href="/service-jobs" className="px-gutter-sm py-gutter-xs rounded font-body text-body-md text-light-on-surface-variant hover:bg-light-surface-container-low hover:text-light-on-surface transition-colors duration-state-change">
                    <span>
                      Job cards
                    </span>
                  </a>
                  <a href="/technicians" className="px-gutter-sm py-gutter-xs rounded font-body text-body-md text-light-on-surface-variant hover:bg-light-surface-container-low hover:text-light-on-surface transition-colors duration-state-change">
                    <span>
                      Technicians
                    </span>
                  </a>
                  <a href="/appointments" className="px-gutter-sm py-gutter-xs rounded font-body text-body-md text-light-on-surface-variant hover:bg-light-surface-container-low hover:text-light-on-surface transition-colors duration-state-change">
                    <span>
                      Appointments
                    </span>
                  </a>
                </div>
              </div>
              <div className="flex flex-col gap-gutter-xs pt-gutter-sm">
                <div className="flex items-center justify-between px-gutter-sm py-gutter-xs text-light-on-surface-variant">
                  <div className="flex items-center gap-gutter-sm">
                    <span className="material-symbols-outlined text-title-lg" aria-hidden="true">
                      inventory_2
                    </span>
                    <span className="font-label text-label-md">
                      {"Inventory & Parts"}
                    </span>
                  </div>
                  <span className="material-symbols-outlined text-body-md" aria-hidden="true">
                    expand_more
                  </span>
                </div>
                <div className="flex flex-col gap-gutter-xs pl-gutter-lg">
                  <a href="/inventory" className="flex items-center justify-between px-gutter-sm py-gutter-xs rounded font-body text-body-md text-light-on-surface-variant hover:bg-light-surface-container-low hover:text-light-on-surface transition-colors duration-state-change">
                    <span>
                      Parts requests
                    </span>
                    <span role="status" className="inline-flex items-center justify-center min-w-6 h-6 px-gutter-xs rounded-full bg-light-tertiary-container text-light-on-tertiary-container tabular-nums">
                      <span className="font-label text-label-sm">
                        2
                      </span>
                    </span>
                  </a>
                  <a href="/inventory" className="px-gutter-sm py-gutter-xs rounded font-body text-body-md text-light-on-surface-variant hover:bg-light-surface-container-low hover:text-light-on-surface transition-colors duration-state-change">
                    <span>
                      Stock
                    </span>
                  </a>
                </div>
              </div>
              <a href="/payments" className="flex items-center gap-gutter-sm px-gutter-sm py-gutter-sm rounded text-light-on-surface-variant hover:bg-light-surface-container-low hover:text-light-on-surface transition-colors duration-state-change">
                <span className="material-symbols-outlined text-title-lg" aria-hidden="true">
                  payments
                </span>
                <span className="font-label text-label-lg">
                  Payments
                </span>
              </a>
              <a href="/reports" className="flex items-center gap-gutter-sm px-gutter-sm py-gutter-sm rounded text-light-on-surface-variant hover:bg-light-surface-container-low hover:text-light-on-surface transition-colors duration-state-change">
                <span className="material-symbols-outlined text-title-lg" aria-hidden="true">
                  bar_chart
                </span>
                <span className="font-label text-label-lg">
                  Reports
                </span>
              </a>
            </nav>
          </div>
          <div className="pt-gutter-md border-t border-light-outline-variant">
            <div className="flex items-center gap-gutter-sm px-gutter-xs py-gutter-xs rounded">
              <div className="w-9 h-9 rounded-full bg-light-secondary-container text-light-on-secondary-container flex items-center justify-center shrink-0">
                <span className="font-label text-label-md">
                  DM
                </span>
              </div>
              <div className="flex flex-col min-w-0">
                <span className="font-label text-label-md text-light-on-surface">
                  Dilani Mendis
                </span>
                <span className="font-body text-body-sm text-light-on-surface-variant">
                  Front Desk
                </span>
              </div>
            </div>
          </div>
        </aside>
        <main className="flex-1 min-w-0 p-gutter-xl">
          <div className="max-w-6xl mx-auto flex flex-col gap-gutter-lg">
            <header className="flex flex-wrap items-center justify-between gap-gutter-md">
              <div className="flex flex-col gap-gutter-xs">
                <p className="font-body text-body-sm text-light-on-surface-variant">
                  Front Desk · Sunday, 27 December 2026
                </p>
                <h1 className="font-headline text-headline-lg text-light-on-surface text-balance">
                  Good morning, Dilani
                </h1>
              </div>
              <button type="button" className="inline-flex items-center justify-center gap-gutter-sm px-gutter-md py-gutter-sm min-h-10 rounded bg-light-primary text-light-on-primary hover:bg-light-primary-container transition-colors duration-state-change">
                <span className="material-symbols-outlined text-title-lg" aria-hidden="true">
                  add
                </span>
                <span className="font-label text-label-lg">
                  New service request
                </span>
              </button>
            </header>
            <section aria-label="Quick job lookup" className="bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-lg flex flex-col gap-gutter-sm">
              <h2 className="font-title text-title-lg text-light-on-surface">
                {"Quick job & customer lookup"}
              </h2>
              <div className="flex flex-wrap items-center gap-gutter-sm">
                <div className="relative flex-1 min-w-64">
                  <span className="material-symbols-outlined text-light-on-surface-variant text-title-lg absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" aria-hidden="true">
                    search
                  </span>
                  <input type="search" aria-label="Quick job lookup" placeholder="Enter job no (SL-JOB00009), phone (077...), or IMEI..." className="w-full pl-10 pr-gutter-md py-gutter-sm min-h-10 rounded bg-light-surface-container-lowest border border-light-outline-variant text-body-md text-light-on-surface placeholder:text-light-on-surface-variant focus:border-light-primary focus:ring-1 focus:ring-light-primary" />
                </div>
                <button type="button" className="px-gutter-lg py-gutter-sm min-h-10 rounded bg-light-secondary-container text-light-on-secondary-container font-label text-label-lg">
                  Find record
                </button>
              </div>
            </section>
            <section className="grid grid-cols-1 sm:grid-cols-3 gap-gutter-md items-stretch">
              <article className="h-full bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-lg flex flex-col justify-between gap-gutter-sm">
                <span className="font-label text-label-md text-light-on-surface-variant">
                  Ready for pickup
                </span>
                <span className="font-headline text-display-lg text-light-primary tabular-nums">
                  4
                </span>
                <span className="font-body text-body-sm text-light-on-surface-variant">
                  LKR 64,200 to collect
                </span>
              </article>
              <article className="h-full bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-lg flex flex-col justify-between gap-gutter-sm">
                <span className="font-label text-label-md text-light-on-surface-variant">
                  Pending requests
                </span>
                <span className="font-headline text-display-lg text-light-tertiary tabular-nums">
                  3
                </span>
                <span className="font-body text-body-sm text-light-on-surface-variant">
                  2 walk-in · 1 WhatsApp
                </span>
              </article>
              <article className="h-full bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-lg flex flex-col justify-between gap-gutter-sm">
                <span className="font-label text-label-md text-light-on-surface-variant">
                  Today&apos;s intake
                </span>
                <span className="font-headline text-display-lg text-light-on-surface tabular-nums">
                  7
                </span>
                <span className="font-body text-body-sm text-light-on-surface-variant">
                  5 phones · 2 DTV/4G
                </span>
              </article>
            </section>
            <section className="bg-light-surface-container-lowest border border-light-outline-variant rounded-md overflow-hidden">
              <header className="px-gutter-lg py-gutter-md border-b border-light-outline-variant flex items-center justify-between">
                <h2 className="font-title text-title-lg text-light-on-surface">
                  Devices ready for customer handover
                </h2>
                <span className="font-body text-body-sm text-light-on-surface-variant">
                  4 awaiting collection
                </span>
              </header>
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse">
                  <thead>
                    <tr className="border-b border-light-outline-variant bg-light-surface-container-low">
                      <th className="px-gutter-lg py-gutter-sm font-label text-label-md text-light-on-surface-variant">
                        Job Card
                      </th>
                      <th className="px-gutter-lg py-gutter-sm font-label text-label-md text-light-on-surface-variant">
                        {"Customer & Phone"}
                      </th>
                      <th className="px-gutter-lg py-gutter-sm font-label text-label-md text-light-on-surface-variant">
                        Device
                      </th>
                      <th className="px-gutter-lg py-gutter-sm font-label text-label-md text-light-on-surface-variant text-right">
                        Balance (LKR)
                      </th>
                      <th className="px-gutter-lg py-gutter-sm font-label text-label-md text-light-on-surface-variant text-right">
                        Action
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-light-surface-container-high">
                    <tr>
                      <td className="px-gutter-lg py-gutter-md font-mono text-mono-md text-light-primary">
                        SL-JOB00005
                      </td>
                      <td className="px-gutter-lg py-gutter-md">
                        <div className="flex flex-col">
                          <span className="font-title text-title-md text-light-on-surface">
                            Mahesh Senanayake
                          </span>
                          <span className="font-body text-body-sm text-light-on-surface-variant tabular-nums">
                            077 889 1204
                          </span>
                        </div>
                      </td>
                      <td className="px-gutter-lg py-gutter-md font-body text-body-md text-light-on-surface">
                        iPhone 14 Pro
                      </td>
                      <td className="px-gutter-lg py-gutter-md font-mono text-mono-md text-light-on-surface text-right tabular-nums">
                        18,500
                      </td>
                      <td className="px-gutter-lg py-gutter-md text-right">
                        <button type="button" className="px-gutter-md py-gutter-xs min-h-9 rounded bg-light-primary text-light-on-primary hover:bg-light-primary-container font-label text-label-md">
                          Hand over
                        </button>
                      </td>
                    </tr>
                    <tr>
                      <td className="px-gutter-lg py-gutter-md font-mono text-mono-md text-light-primary">
                        SL-JOB00004
                      </td>
                      <td className="px-gutter-lg py-gutter-md">
                        <div className="flex flex-col">
                          <span className="font-title text-title-md text-light-on-surface">
                            Kavitha Rajapaksa
                          </span>
                          <span className="font-body text-body-sm text-light-on-surface-variant tabular-nums">
                            071 334 9087
                          </span>
                        </div>
                      </td>
                      <td className="px-gutter-lg py-gutter-md font-body text-body-md text-light-on-surface">
                        iPhone 13
                      </td>
                      <td className="px-gutter-lg py-gutter-md font-mono text-mono-md text-light-on-surface text-right tabular-nums">
                        28,400
                      </td>
                      <td className="px-gutter-lg py-gutter-md text-right">
                        <button type="button" className="px-gutter-md py-gutter-xs min-h-9 rounded bg-light-primary text-light-on-primary hover:bg-light-primary-container font-label text-label-md">
                          Hand over
                        </button>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </section>
          </div>
        </main>
      </div>
    </div>
  );
}
