export default function TechnicianMyDayMobilePage() {
  return (
    <div className="min-h-screen bg-light-surface text-light-on-surface font-body antialiased">
      <div className="min-h-[1024px] flex flex-col lg:flex-row bg-light-surface pb-24 lg:pb-0">
        <aside className="hidden lg:flex w-60 shrink-0 min-h-[1024px] bg-light-surface-container-lowest border-r border-light-outline-variant p-gutter-md flex-col justify-between">
          <div className="flex flex-col gap-gutter-lg">
            <div className="flex items-center gap-gutter-sm px-gutter-xs py-gutter-xs">
              <div className="w-9 h-9 rounded bg-light-primary text-light-on-primary flex items-center justify-center shrink-0">
                <span className="material-symbols-outlined text-title-lg" aria-hidden="true">
                  build_circle
                </span>
              </div>
              <div className="flex flex-col">
                <span className="font-headline text-title-md text-light-on-surface leading-tight">
                  Silverline
                </span>
                <span className="font-label text-label-sm text-light-on-surface-variant">
                  ServiceFlow
                </span>
              </div>
            </div>
            <nav aria-label="Technician sidebar" className="flex flex-col gap-gutter-xs">
              <a href="/technician-my-day-mobile" aria-current="page" className="flex items-center gap-gutter-sm px-gutter-sm py-gutter-sm min-h-10 rounded bg-light-secondary-container text-light-on-secondary-container">
                <span className="material-symbols-outlined text-title-lg" style={{ fontVariationSettings: "'FILL' 1" }} aria-hidden="true">
                  today
                </span>
                <span className="font-label text-label-lg">
                  My Day
                </span>
              </a>
              <a href="/service-jobs" className="flex items-center justify-between px-gutter-sm py-gutter-sm min-h-10 rounded text-light-on-surface-variant hover:bg-light-surface-container-low hover:text-light-on-surface">
                <span className="flex items-center gap-gutter-sm">
                  <span className="material-symbols-outlined text-title-lg" aria-hidden="true">
                    assignment
                  </span>
                  <span className="font-label text-label-lg">
                    My Jobs
                  </span>
                </span>
                <span className="px-gutter-xs py-0.5 rounded-full bg-light-surface-container text-light-on-surface-variant font-label text-label-sm tabular-nums">
                  3
                </span>
              </a>
              <a href="/technician-my-parts-mobile" className="flex items-center justify-between px-gutter-sm py-gutter-sm min-h-10 rounded text-light-on-surface-variant hover:bg-light-surface-container-low hover:text-light-on-surface">
                <span className="flex items-center gap-gutter-sm">
                  <span className="material-symbols-outlined text-title-lg" aria-hidden="true">
                    inventory_2
                  </span>
                  <span className="font-label text-label-lg">
                    My Parts
                  </span>
                </span>
                <span className="px-gutter-xs py-0.5 rounded-full bg-light-warning-container text-light-on-warning-container font-label text-label-sm tabular-nums">
                  2
                </span>
              </a>
              <a href="/technician-profile-mobile" className="flex items-center gap-gutter-sm px-gutter-sm py-gutter-sm min-h-10 rounded text-light-on-surface-variant hover:bg-light-surface-container-low hover:text-light-on-surface">
                <span className="material-symbols-outlined text-title-lg" aria-hidden="true">
                  person
                </span>
                <span className="font-label text-label-lg">
                  Profile
                </span>
              </a>
            </nav>
          </div>
          <div className="pt-gutter-md border-t border-light-outline-variant">
            <div className="flex items-center gap-gutter-sm px-gutter-xs py-gutter-xs rounded">
              <div className="w-9 h-9 rounded-full bg-light-primary-container text-light-on-primary-container flex items-center justify-center shrink-0">
                <span className="font-label text-label-md">
                  KP
                </span>
              </div>
              <div className="flex flex-col min-w-0">
                <span className="font-label text-label-md text-light-on-surface">
                  Kasun Perera
                </span>
                <span className="font-body text-body-sm text-light-on-surface-variant">
                  Technician
                </span>
              </div>
            </div>
          </div>
        </aside>
        <header className="lg:hidden sticky top-0 z-20 bg-light-surface-container-lowest border-b border-light-outline-variant px-gutter-md py-gutter-md flex items-center justify-between gap-gutter-sm">
          <div className="flex items-center gap-gutter-sm">
            <div className="w-10 h-10 rounded-full bg-light-primary text-light-on-primary flex items-center justify-center shrink-0">
              <span className="font-label text-label-md">
                KP
              </span>
            </div>
            <div className="flex flex-col">
              <h1 className="font-headline text-title-lg text-light-on-surface leading-tight">
                Hi, Kasun
              </h1>
              <p className="font-body text-body-sm text-light-on-surface-variant">
                Sun, 27 Dec · Mobile Repair
              </p>
            </div>
          </div>
          <div className="flex items-center gap-gutter-xs">
            <span className="inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-light-success-container text-light-on-success-container">
              <span className="w-2 h-2 rounded-full bg-light-success" aria-hidden="true" />
              <span className="font-label text-label-sm">
                On duty
              </span>
            </span>
          </div>
        </header>
        <main className="flex-1 min-w-0 px-gutter-md py-gutter-lg lg:p-gutter-xl">
          <div className="max-w-6xl mx-auto flex flex-col gap-gutter-lg">
            <header className="hidden lg:flex items-center justify-between gap-gutter-md">
              <div className="flex flex-col gap-gutter-xs">
                <p className="font-body text-body-sm text-light-on-surface-variant">
                  {"Sunday, 27 December 2026 · Mobile Repair & DTV"}
                </p>
                <h1 className="font-headline text-headline-lg text-light-on-surface">
                  Good morning, Kasun
                </h1>
              </div>
              <span className="inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-light-success-container text-light-on-success-container">
                <span className="w-2 h-2 rounded-full bg-light-success" aria-hidden="true" />
                <span className="font-label text-label-sm">
                  On duty
                </span>
              </span>
            </header>
            <section aria-label="Today at a glance" className="grid grid-cols-2 lg:grid-cols-4 gap-gutter-sm lg:gap-gutter-md items-stretch">
              <article className="h-full bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-md flex flex-col justify-between gap-gutter-xs">
                <span className="font-label text-label-sm text-light-on-surface-variant">
                  Active jobs
                </span>
                <span className="font-headline text-headline-md text-light-on-surface tabular-nums">
                  2
                </span>
                <span className="font-body text-body-sm text-light-on-surface-variant">
                  1 in-shop · 1 visit
                </span>
              </article>
              <article className="h-full bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-md flex flex-col justify-between gap-gutter-xs">
                <span className="font-label text-label-sm text-light-on-surface-variant">
                  Parts with me
                </span>
                <span className="font-headline text-headline-md text-light-primary tabular-nums">
                  2
                </span>
                <span className="font-body text-body-sm text-light-on-surface-variant">
                  Accounted for
                </span>
              </article>
            </section>
            <section aria-label="My assigned jobs" className="flex flex-col gap-gutter-sm">
              <div className="flex items-center justify-between">
                <h2 className="font-title text-title-lg text-light-on-surface">
                  My assigned jobs
                </h2>
                <a href="/service-jobs" className="font-label text-label-md text-light-primary">
                  See all
                </a>
              </div>
              <article className="bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-md flex flex-col gap-gutter-md">
                <header className="flex items-start justify-between gap-gutter-sm">
                  <div className="flex flex-col gap-gutter-xs">
                    <span className="font-mono text-mono-md text-light-primary">
                      SL-JOB00009
                    </span>
                    <h3 className="font-title text-title-md text-light-on-surface">
                      Samsung Galaxy A54
                    </h3>
                  </div>
                  <span role="status" className="inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-light-info-container text-light-on-info-container shrink-0">
                    <span className="material-symbols-outlined text-label-md" aria-hidden="true">
                      biotech
                    </span>
                    <span className="font-label text-label-sm">
                      Diagnosing
                    </span>
                  </span>
                </header>
                <div className="flex flex-col gap-gutter-xs">
                  <p className="font-body text-body-md text-light-on-surface-variant">
                    Touchscreen unresponsive after drop
                  </p>
                  <p className="font-body text-body-sm text-light-on-surface-variant">
                    Customer: Nimali Silva · Walk-in
                  </p>
                </div>
                <footer className="grid grid-cols-2 gap-gutter-sm">
                  <button type="button" className="inline-flex items-center justify-center gap-gutter-xs px-gutter-sm py-gutter-sm min-h-[40px] rounded bg-light-primary text-light-on-primary hover:bg-light-primary-container transition-colors duration-state-change">
                    <span className="material-symbols-outlined text-title-md" aria-hidden="true">
                      edit_note
                    </span>
                    <span className="font-label text-label-md">
                      Log diagnosis
                    </span>
                  </button>
                  <button type="button" className="inline-flex items-center justify-center gap-gutter-xs px-gutter-sm py-gutter-sm min-h-[40px] rounded bg-light-surface-container-lowest text-light-on-surface border border-light-outline-variant hover:bg-light-surface-container-low transition-colors duration-state-change">
                    <span className="material-symbols-outlined text-title-md" aria-hidden="true">
                      build
                    </span>
                    <span className="font-label text-label-md">
                      Request part
                    </span>
                  </button>
                </footer>
              </article>
            </section>
            <section aria-label="Upcoming field visit" className="flex flex-col gap-gutter-sm">
              <h2 className="font-title text-title-lg text-light-on-surface">
                Upcoming field visit
              </h2>
              <article className="bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-md flex flex-col gap-gutter-md">
                <header className="flex items-start justify-between gap-gutter-sm">
                  <div className="flex flex-col gap-gutter-xs">
                    <span className="font-mono text-mono-md text-light-primary tabular-nums">
                      09:30 – 11:00 · SL-JOB00008
                    </span>
                    <h3 className="font-title text-title-md text-light-on-surface">
                      {"DTV dish & decoder setup"}
                    </h3>
                  </div>
                  <span className="inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-light-secondary-container text-light-on-secondary-container shrink-0">
                    <span className="material-symbols-outlined text-label-md" aria-hidden="true">
                      event
                    </span>
                    <span className="font-label text-label-sm">
                      Scheduled
                    </span>
                  </span>
                </header>
                <div className="flex flex-col gap-gutter-xs">
                  <p className="font-body text-body-md text-light-on-surface">
                    Dinesh Fernando
                  </p>
                  <p className="font-body text-body-sm text-light-on-surface-variant">
                    42 Lake Road, Battaramulla
                  </p>
                </div>
                <footer className="grid grid-cols-2 gap-gutter-sm">
                  <button type="button" className="inline-flex items-center justify-center gap-gutter-xs px-gutter-sm py-gutter-sm min-h-[40px] rounded bg-light-surface-container-lowest text-light-on-surface border border-light-outline-variant hover:bg-light-surface-container-low transition-colors duration-state-change">
                    <span className="material-symbols-outlined text-title-md" aria-hidden="true">
                      call
                    </span>
                    <span className="font-label text-label-md">
                      Call customer
                    </span>
                  </button>
                  <button type="button" className="inline-flex items-center justify-center gap-gutter-xs px-gutter-sm py-gutter-sm min-h-[40px] rounded bg-light-primary text-light-on-primary hover:bg-light-primary-container transition-colors duration-state-change">
                    <span className="material-symbols-outlined text-title-md" aria-hidden="true">
                      play_arrow
                    </span>
                    <span className="font-label text-label-md">
                      Start visit
                    </span>
                  </button>
                </footer>
              </article>
            </section>
            <section aria-label="Parts in custody" className="flex flex-col gap-gutter-sm">
              <div className="flex items-center justify-between">
                <h2 className="font-title text-title-lg text-light-on-surface">
                  Parts with me
                </h2>
                <span className="font-body text-body-sm text-light-on-surface-variant">
                  Log usage before closing
                </span>
              </div>
              <div className="bg-light-surface-container-lowest border border-light-outline-variant rounded-md divide-y divide-light-surface-container-high">
                <div className="p-gutter-md flex items-center justify-between gap-gutter-sm">
                  <div className="flex flex-col gap-gutter-xs min-w-0">
                    <span className="font-title text-title-md text-light-on-surface">
                      Display adhesive
                    </span>
                    <span className="font-mono text-mono-md text-light-on-surface-variant tabular-nums">
                      SL-JOB00009 · 1 remaining
                    </span>
                  </div>
                  <div className="flex items-center gap-gutter-xs shrink-0">
                    <button type="button" className="px-gutter-sm py-gutter-xs min-h-[36px] rounded bg-light-secondary-container text-light-on-secondary-container font-label text-label-md">
                      Use
                    </button>
                    <button type="button" className="px-gutter-sm py-gutter-xs min-h-[36px] rounded border border-light-outline-variant text-light-on-surface font-label text-label-md">
                      Return
                    </button>
                  </div>
                </div>
                <div className="p-gutter-md flex items-center justify-between gap-gutter-sm">
                  <div className="flex flex-col gap-gutter-xs min-w-0">
                    <span className="font-title text-title-md text-light-on-surface">
                      Display assembly, A54
                    </span>
                    <span className="font-mono text-mono-md text-light-on-surface-variant tabular-nums">
                      SL-JOB00009 · 1 remaining
                    </span>
                  </div>
                  <div className="flex items-center gap-gutter-xs shrink-0">
                    <button type="button" className="px-gutter-sm py-gutter-xs min-h-[36px] rounded bg-light-secondary-container text-light-on-secondary-container font-label text-label-md">
                      Use
                    </button>
                    <button type="button" className="px-gutter-sm py-gutter-xs min-h-[36px] rounded border border-light-outline-variant text-light-on-surface font-label text-label-md">
                      Return
                    </button>
                  </div>
                </div>
              </div>
            </section>
          </div>
        </main>
        <nav aria-label="Technician navigation" className="lg:hidden fixed bottom-0 inset-x-0 z-30 bg-light-surface-container-lowest border-t border-light-outline-variant px-gutter-sm py-gutter-xs grid grid-cols-4 gap-gutter-xs">
          <a href="/technician-my-day-mobile" aria-current="page" className="flex flex-col items-center justify-center gap-gutter-xs py-gutter-xs rounded text-light-primary">
            <span className="material-symbols-outlined text-title-lg" style={{ fontVariationSettings: "'FILL' 1" }} aria-hidden="true">
              today
            </span>
            <span className="font-label text-label-sm">
              My Day
            </span>
          </a>
          <a href="/service-jobs" className="flex flex-col items-center justify-center gap-gutter-xs py-gutter-xs rounded text-light-on-surface-variant">
            <span className="material-symbols-outlined text-title-lg" aria-hidden="true">
              assignment
            </span>
            <span className="font-label text-label-sm">
              Jobs
            </span>
          </a>
          <a href="/technician-my-parts-mobile" className="flex flex-col items-center justify-center gap-gutter-xs py-gutter-xs rounded text-light-on-surface-variant">
            <span className="material-symbols-outlined text-title-lg" aria-hidden="true">
              inventory_2
            </span>
            <span className="font-label text-label-sm">
              My Parts
            </span>
          </a>
          <a href="/technician-profile-mobile" className="flex flex-col items-center justify-center gap-gutter-xs py-gutter-xs rounded text-light-on-surface-variant">
            <span className="material-symbols-outlined text-title-lg" aria-hidden="true">
              person
            </span>
            <span className="font-label text-label-sm">
              Profile
            </span>
          </a>
        </nav>
      </div>
    </div>
  );
}
