export default function ManagerDashboardPage() {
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
              <div className="w-9 h-9 rounded-full bg-light-primary-container text-light-on-primary-container flex items-center justify-center shrink-0">
                <span className="font-label text-label-md">
                  RW
                </span>
              </div>
              <div className="flex flex-col min-w-0">
                <span className="font-label text-label-md text-light-on-surface">
                  Rohan Wijesinghe
                </span>
                <span className="font-body text-body-sm text-light-on-surface-variant">
                  Branch Manager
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
                  Head Office · Sunday, 27 December 2026
                </p>
                <h1 className="font-headline text-headline-lg text-light-on-surface text-balance">
                  Good morning, Rohan
                </h1>
              </div>
              <div className="flex items-center gap-gutter-md">
                <div className="relative">
                  <span className="material-symbols-outlined text-light-on-surface-variant text-title-lg absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" aria-hidden="true">
                    search
                  </span>
                  <input type="search" aria-label="Search jobs, customers, or IMEI" placeholder="Search job no, customer, or IMEI..." className="w-72 pl-10 pr-gutter-md py-gutter-sm min-h-[40px] rounded bg-light-surface-container-lowest border border-light-outline-variant text-body-md text-light-on-surface placeholder:text-light-on-surface-variant focus:border-light-primary focus:ring-1 focus:ring-light-primary" />
                </div>
                <div className="relative">
                  <button id="notificationsToggle" type="button" aria-label="Notifications" aria-expanded="false" aria-controls="notificationsPanel" className="relative inline-flex items-center justify-center w-10 h-10 rounded bg-light-surface-container-lowest border border-light-outline-variant text-light-on-surface hover:bg-light-surface-container focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-light-primary transition-colors duration-state-change ease-state-change">
                    <span className="material-symbols-outlined text-title-lg" aria-hidden="true">
                      notifications
                    </span>
                    <span id="notificationsCount" className="absolute -top-1 -right-1 inline-flex items-center justify-center min-w-4 h-4 px-1 rounded-full bg-light-tertiary text-light-on-primary font-label text-label-sm tabular-nums">
                      3
                    </span>
                  </button>
                  <section id="notificationsPanel" aria-label="Notifications" className="hidden absolute right-0 top-12 z-30 w-80 bg-light-surface-container-lowest border border-light-outline-variant rounded-md shadow-lg p-gutter-md flex flex-col gap-gutter-sm">
                    <header className="flex items-center justify-between pb-gutter-sm border-b border-light-outline-variant">
                      <h2 className="font-title text-title-md text-light-on-surface">
                        Notifications
                      </h2>
                      <button id="markAllReadBtn" type="button" className="font-label text-label-sm text-light-primary hover:underline">
                        Mark all read
                      </button>
                    </header>
                    <ul className="flex flex-col divide-y divide-light-surface-container-high">
                      <li className="py-gutter-sm flex flex-col gap-gutter-xs">
                        <div className="flex items-center justify-between gap-gutter-sm">
                          <span className="font-title text-title-md text-light-on-surface">
                            Parts approval needed
                          </span>
                          <span className="font-body text-body-sm text-light-on-surface-variant tabular-nums">
                            5m ago
                          </span>
                        </div>
                        <p className="font-body text-body-sm text-light-on-surface-variant">
                          PR-0008 for SL-JOB00009 requested by Kasun Perera.
                        </p>
                      </li>
                      <li className="py-gutter-sm flex flex-col gap-gutter-xs">
                        <div className="flex items-center justify-between gap-gutter-sm">
                          <span className="font-title text-title-md text-light-on-surface">
                            Ready for quality check
                          </span>
                          <span className="font-body text-body-sm text-light-on-surface-variant tabular-nums">
                            22m ago
                          </span>
                        </div>
                        <p className="font-body text-body-sm text-light-on-surface-variant">
                          SL-JOB00003 repair completed by Nuwan Perera.
                        </p>
                      </li>
                      <li className="py-gutter-sm flex flex-col gap-gutter-xs">
                        <div className="flex items-center justify-between gap-gutter-sm">
                          <span className="font-title text-title-md text-light-on-surface">
                            Low stock alert
                          </span>
                          <span className="font-body text-body-sm text-light-on-surface-variant tabular-nums">
                            1h ago
                          </span>
                        </div>
                        <p className="font-body text-body-sm text-light-on-surface-variant">
                          Galaxy A54 Display assembly has 2 units remaining.
                        </p>
                      </li>
                    </ul>
                  </section>
                </div>
                <button type="button" className="inline-flex items-center justify-center gap-gutter-sm px-gutter-md py-gutter-sm min-h-[40px] rounded bg-light-primary text-light-on-primary hover:bg-light-primary-container focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-light-primary transition-colors duration-state-change ease-state-change">
                  <span className="material-symbols-outlined text-title-lg" aria-hidden="true">
                    add
                  </span>
                  <span className="font-label text-label-lg">
                    New job card
                  </span>
                </button>
              </div>
            </header>
            <section aria-label="Operational summary" className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-gutter-md items-stretch">
              <article className="h-full bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-lg flex flex-col justify-between gap-gutter-sm">
                <header className="flex items-center justify-between gap-gutter-sm">
                  <h2 className="font-label text-label-md text-light-on-surface-variant">
                    Open jobs
                  </h2>
                  <span className="material-symbols-outlined text-light-primary text-title-lg" aria-hidden="true">
                    assignment
                  </span>
                </header>
                <div className="flex flex-col gap-gutter-xs">
                  <p className="font-headline text-display-lg text-light-on-surface tabular-nums">
                    14
                  </p>
                  <p className="font-body text-body-sm text-light-on-surface-variant tabular-nums">
                    9 in-shop · 5 field visits
                  </p>
                </div>
              </article>
              <article className="h-full bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-lg flex flex-col justify-between gap-gutter-sm">
                <header className="flex items-center justify-between gap-gutter-sm">
                  <h2 className="font-label text-label-md text-light-on-surface-variant">
                    Waiting for parts
                  </h2>
                  <span className="material-symbols-outlined text-light-warning text-title-lg" aria-hidden="true">
                    hourglass_top
                  </span>
                </header>
                <div className="flex flex-col gap-gutter-xs">
                  <p className="font-headline text-display-lg text-light-on-surface tabular-nums">
                    3
                  </p>
                  <p className="font-body text-body-sm text-light-on-surface-variant tabular-nums">
                    Oldest waiting 3 days
                  </p>
                </div>
              </article>
              <article className="h-full bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-lg flex flex-col justify-between gap-gutter-sm">
                <header className="flex items-center justify-between gap-gutter-sm">
                  <h2 className="font-label text-label-md text-light-on-surface-variant">
                    Pending approvals
                  </h2>
                  <span className="material-symbols-outlined text-light-tertiary text-title-lg" aria-hidden="true">
                    fact_check
                  </span>
                </header>
                <div className="flex flex-col gap-gutter-xs">
                  <p className="font-headline text-display-lg text-light-on-surface tabular-nums">
                    2
                  </p>
                  <p className="font-body text-body-sm text-light-on-surface-variant">
                    Parts requests from techs
                  </p>
                </div>
              </article>
              <article className="h-full bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-lg flex flex-col justify-between gap-gutter-sm">
                <header className="flex items-center justify-between gap-gutter-sm">
                  <h2 className="font-label text-label-md text-light-on-surface-variant">
                    Visits today
                  </h2>
                  <span className="material-symbols-outlined text-light-info text-title-lg" aria-hidden="true">
                    directions_car
                  </span>
                </header>
                <div className="flex flex-col gap-gutter-xs">
                  <p className="font-headline text-display-lg text-light-on-surface tabular-nums">
                    4
                  </p>
                  <p className="font-body text-body-sm text-light-on-surface-variant tabular-nums">
                    Next visit at 09:30
                  </p>
                </div>
              </article>
            </section>
            <section className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start">
              <div className="lg:col-span-8 flex flex-col gap-gutter-md">
                <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
                  <div className="flex flex-col">
                    <h2 className="font-headline text-headline-md text-light-on-surface">
                      Jobs needing attention
                    </h2>
                    <p className="font-body text-body-sm text-light-on-surface-variant">
                      Prioritized by customer wait time and pending parts
                    </p>
                  </div>
                  <a href="/service-jobs" className="font-label text-label-md text-light-primary hover:underline">
                    View all job cards
                  </a>
                </div>
                <div className="bg-light-surface-container-lowest border border-light-outline-variant rounded-md overflow-hidden">
                  <table className="w-full text-left border-collapse">
                    <thead className="bg-light-surface-container-low border-b border-light-outline-variant">
                      <tr>
                        <th scope="col" className="px-gutter-md py-gutter-sm text-light-on-surface-variant">
                          <span className="font-label text-label-md">
                            {"Job & Device"}
                          </span>
                        </th>
                        <th scope="col" className="px-gutter-md py-gutter-sm text-light-on-surface-variant">
                          <span className="font-label text-label-md">
                            Customer
                          </span>
                        </th>
                        <th scope="col" className="px-gutter-md py-gutter-sm text-light-on-surface-variant">
                          <span className="font-label text-label-md">
                            Status
                          </span>
                        </th>
                        <th scope="col" className="px-gutter-md py-gutter-sm text-light-on-surface-variant text-right">
                          <span className="font-label text-label-md">
                            Age
                          </span>
                        </th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-light-surface-container-high">
                      <tr className="hover:bg-light-surface-container-low transition-colors duration-state-change">
                        <td className="px-gutter-md py-gutter-md">
                          <div className="flex flex-col">
                            <span className="font-mono text-mono-md text-light-primary">
                              SL-JOB00009
                            </span>
                            <span className="font-body text-body-sm text-light-on-surface-variant">
                              Samsung Galaxy A54
                            </span>
                          </div>
                        </td>
                        <td className="px-gutter-md py-gutter-md">
                          <div className="flex flex-col">
                            <span className="font-body text-body-md text-light-on-surface">
                              Nimali Silva
                            </span>
                            <span className="font-body text-body-sm text-light-on-surface-variant">
                              Tech: Kasun P.
                            </span>
                          </div>
                        </td>
                        <td className="px-gutter-md py-gutter-md">
                          <span role="status" className="inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-light-info-container text-light-on-info-container">
                            <span className="material-symbols-outlined text-label-md" aria-hidden="true">
                              biotech
                            </span>
                            <span className="font-label text-label-sm">
                              Diagnosing
                            </span>
                          </span>
                        </td>
                        <td className="px-gutter-md py-gutter-md text-right tabular-nums">
                          <span className="font-body text-body-md text-light-on-surface-variant">
                            Today
                          </span>
                        </td>
                      </tr>
                      <tr className="hover:bg-light-surface-container-low transition-colors duration-state-change">
                        <td className="px-gutter-md py-gutter-md">
                          <div className="flex flex-col">
                            <span className="font-mono text-mono-md text-light-primary">
                              SL-JOB00008
                            </span>
                            <span className="font-body text-body-sm text-light-on-surface-variant">
                              DTV installation
                            </span>
                          </div>
                        </td>
                        <td className="px-gutter-md py-gutter-md">
                          <div className="flex flex-col">
                            <span className="font-body text-body-md text-light-on-surface">
                              Dinesh Fernando
                            </span>
                            <span className="font-body text-body-sm text-light-on-surface-variant">
                              Tech: Ruwan K.
                            </span>
                          </div>
                        </td>
                        <td className="px-gutter-md py-gutter-md">
                          <span role="status" className="inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-light-secondary-container text-light-on-secondary-container">
                            <span className="material-symbols-outlined text-label-md" aria-hidden="true">
                              event
                            </span>
                            <span className="font-label text-label-sm">
                              Scheduled
                            </span>
                          </span>
                        </td>
                        <td className="px-gutter-md py-gutter-md text-right tabular-nums">
                          <span className="font-body text-body-md text-light-on-surface-variant">
                            1 day
                          </span>
                        </td>
                      </tr>
                      <tr className="hover:bg-light-surface-container-low transition-colors duration-state-change">
                        <td className="px-gutter-md py-gutter-md">
                          <div className="flex flex-col">
                            <span className="font-mono text-mono-md text-light-primary">
                              SL-JOB00007
                            </span>
                            <span className="font-body text-body-sm text-light-on-surface-variant">
                              4G outdoor router
                            </span>
                          </div>
                        </td>
                        <td className="px-gutter-md py-gutter-md">
                          <div className="flex flex-col">
                            <span className="font-body text-body-md text-light-on-surface">
                              Kavitha Rajapaksa
                            </span>
                            <span className="font-body text-body-sm text-light-on-surface-variant">
                              Tech: Nuwan P.
                            </span>
                          </div>
                        </td>
                        <td className="px-gutter-md py-gutter-md">
                          <span role="status" className="inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-light-warning-container text-light-on-warning-container">
                            <span className="material-symbols-outlined text-label-md" aria-hidden="true">
                              hourglass_top
                            </span>
                            <span className="font-label text-label-sm">
                              Waiting for parts
                            </span>
                          </span>
                        </td>
                        <td className="px-gutter-md py-gutter-md text-right tabular-nums">
                          <span className="font-body text-body-md text-light-warning">
                            3 days
                          </span>
                        </td>
                      </tr>
                      <tr className="hover:bg-light-surface-container-low transition-colors duration-state-change">
                        <td className="px-gutter-md py-gutter-md">
                          <div className="flex flex-col">
                            <span className="font-mono text-mono-md text-light-primary">
                              SL-JOB00006
                            </span>
                            <span className="font-body text-body-sm text-light-on-surface-variant">
                              Redmi Note 12
                            </span>
                          </div>
                        </td>
                        <td className="px-gutter-md py-gutter-md">
                          <div className="flex flex-col">
                            <span className="font-body text-body-md text-light-on-surface">
                              Ashan Bandara
                            </span>
                            <span className="font-body text-body-sm text-light-on-surface-variant">
                              Awaiting pickup
                            </span>
                          </div>
                        </td>
                        <td className="px-gutter-md py-gutter-md">
                          <span role="status" className="inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-light-success-container text-light-on-success-container">
                            <span className="material-symbols-outlined text-label-md" aria-hidden="true">
                              check_circle
                            </span>
                            <span className="font-label text-label-sm">
                              Ready to collect
                            </span>
                          </span>
                        </td>
                        <td className="px-gutter-md py-gutter-md text-right tabular-nums">
                          <span className="font-body text-body-md text-light-on-surface-variant">
                            4 days
                          </span>
                        </td>
                      </tr>
                      <tr className="hover:bg-light-surface-container-low transition-colors duration-state-change">
                        <td className="px-gutter-md py-gutter-md">
                          <div className="flex flex-col">
                            <span className="font-mono text-mono-md text-light-primary">
                              SL-JOB00005
                            </span>
                            <span className="font-body text-body-sm text-light-on-surface-variant">
                              iPhone 11
                            </span>
                          </div>
                        </td>
                        <td className="px-gutter-md py-gutter-md">
                          <div className="flex flex-col">
                            <span className="font-body text-body-md text-light-on-surface">
                              Tharushi Jayawardena
                            </span>
                            <span className="font-body text-body-sm text-light-on-surface-variant">
                              Tech: Kasun P.
                            </span>
                          </div>
                        </td>
                        <td className="px-gutter-md py-gutter-md">
                          <span role="status" className="inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-light-info-container text-light-on-info-container">
                            <span className="material-symbols-outlined text-label-md" aria-hidden="true">
                              biotech
                            </span>
                            <span className="font-label text-label-sm">
                              Diagnosing
                            </span>
                          </span>
                        </td>
                        <td className="px-gutter-md py-gutter-md text-right tabular-nums">
                          <span className="font-body text-body-md text-light-error">
                            6 days
                          </span>
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>
              <div className="lg:col-span-4 flex flex-col gap-gutter-lg">
                <article className="bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-lg flex flex-col gap-gutter-md">
                  <header className="flex items-center justify-between gap-gutter-sm">
                    <h2 className="font-title text-title-lg text-light-on-surface">
                      Today&apos;s field visits
                    </h2>
                    <a href="/appointments" className="font-label text-label-md text-light-primary hover:underline">
                      Schedule
                    </a>
                  </header>
                  <div className="flex flex-col gap-gutter-md">
                    <div className="flex items-start gap-gutter-sm p-gutter-sm rounded bg-light-surface-container-low">
                      <span className="font-mono text-mono-md text-light-primary tabular-nums shrink-0">
                        09:30
                      </span>
                      <div className="flex flex-col gap-gutter-xs">
                        <span className="font-title text-title-md text-light-on-surface">
                          DTV installation
                        </span>
                        <span className="font-body text-body-sm text-light-on-surface-variant">
                          Ruwan Kumara · Battaramulla
                        </span>
                      </div>
                    </div>
                    <div className="flex items-start gap-gutter-sm p-gutter-sm rounded bg-light-surface-container-low">
                      <span className="font-mono text-mono-md text-light-primary tabular-nums shrink-0">
                        14:00
                      </span>
                      <div className="flex flex-col gap-gutter-xs">
                        <span className="font-title text-title-md text-light-on-surface">
                          4G router signal fault
                        </span>
                        <span className="font-body text-body-sm text-light-on-surface-variant">
                          Nuwan Perera · Nugegoda
                        </span>
                      </div>
                    </div>
                  </div>
                </article>
                <article className="bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-lg flex flex-col gap-gutter-md">
                  <header className="flex items-start justify-between gap-gutter-sm">
                    <div className="flex flex-col gap-gutter-xs">
                      <h2 className="font-title text-title-lg text-light-on-surface">
                        Parts approval needed
                      </h2>
                      <p className="font-mono text-mono-md text-light-on-surface-variant">
                        PR-0008 · Kasun Perera
                      </p>
                    </div>
                    <span className="inline-flex items-center justify-center px-gutter-sm py-gutter-xs rounded-full bg-light-warning-container text-light-on-warning-container font-label text-label-sm">
                      Pending
                    </span>
                  </header>
                  <div>
                    <p className="font-body text-body-md text-light-on-surface-variant text-pretty">
                      {" Display assembly (A54) and display adhesive requested for "}
                      <span className="font-mono text-mono-md text-light-on-surface">
                        SL-JOB00009
                      </span>
                      {". "}
                    </p>
                  </div>
                  <footer className="flex items-center gap-gutter-sm">
                    <button type="button" className="inline-flex items-center justify-center gap-gutter-sm px-gutter-md py-gutter-sm min-h-[40px] rounded bg-light-primary text-light-on-primary hover:bg-light-primary-container focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-light-primary transition-colors duration-state-change ease-state-change">
                      <span className="font-label text-label-lg">
                        Review request
                      </span>
                    </button>
                  </footer>
                </article>
              </div>
            </section>
          </div>
        </main>
      </div>
    </div>
  );
}
