import { Check, Circle, CircleDashed, Route } from 'lucide-react'

const statuses = {
  completed: {
    label: 'Completed',
    icon: Check,
    badge: 'bg-teal-50 text-teal-800 dark:bg-teal-950 dark:text-teal-300',
    bar: 'bg-teal-400',
  },
  inProgress: {
    label: 'In progress',
    icon: CircleDashed,
    badge: 'bg-amber-50 text-amber-900 dark:bg-amber-950 dark:text-amber-200',
    bar: 'bg-amber-300',
  },
  planned: {
    label: 'Planned',
    icon: Circle,
    badge: 'bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300',
    bar: 'bg-slate-600',
  },
}

const phases = [
  {
    title: 'Foundation',
    status: 'completed',
    delivered: 'Application shell, API, database migrations, sign-in, role permissions, and the journal posting engine.',
  },
  {
    title: 'Master data',
    status: 'completed',
    delivered: 'Business settings, products, categories, brands, manufacturers, units and conversions, warehouses, business partners, and opening-balance drafts.',
  },
  {
    title: 'Inventory',
    status: 'completed',
    delivered: 'Stock ledger, adjustments, reservations, transfers, counts, batch allocation, valuation, low-stock alerts, and stock-to-ledger reconciliation.',
  },
  {
    title: 'Purchasing, sales & POS',
    status: 'inProgress',
    delivered: 'Purchase orders, partial receiving and matching, supplier billing, sales and POS, printable invoices, settlements, and linked returns.',
    remaining: 'Standalone credit and debit notes and landed charges billed by a separate vendor. Unapplied advances are available in Accounting.',
  },
  {
    title: 'Accounting',
    status: 'completed',
    delivered: 'Journals and fiscal locks, cash and bank books, aged receivables and payables, party openings, advance corrections, supplier expense payables, grouped bank matching, financial statements, and configurable payment reminders.',
  },
  {
    title: 'Manufacturing',
    status: 'planned',
    remaining: 'Bills of materials, production schedules and orders, batch consumption and output, quality checks, costing, and traceability.',
  },
  {
    title: 'Dashboard & reporting',
    status: 'inProgress',
    delivered: 'Dashboard counts for administration and master data, plus inventory valuation and reconciliation views.',
    remaining: 'Transaction metrics, the full report catalog, drill-downs, and PDF and Excel exports.',
  },
  {
    title: 'Testing, optimization & deployment',
    status: 'planned',
    remaining: 'Full ERP workflow verification, security and load testing, backup and restore drills, and release validation.',
  },
]

const statusCounts = Object.entries(statuses).map(([key, status]) => ({
  ...status,
  count: phases.filter((phase) => phase.status === key).length,
}))

export default function RoadmapPage() {
  return (
    <div className="space-y-8">
      <section className="overflow-hidden rounded-2xl bg-slate-950 text-white ring-1 ring-inset ring-white/10" aria-labelledby="roadmap-title">
        <div className="grid gap-8 bg-linear-to-br from-teal-900/65 to-transparent p-6 sm:p-8 xl:grid-cols-[minmax(0,1fr)_minmax(18rem,0.75fr)] xl:items-center">
          <div>
            <div className="mb-5 inline-flex rounded-xl border border-teal-200/25 bg-teal-200/10 p-2.5 text-teal-200">
              <Route className="size-5" aria-hidden="true" />
            </div>
            <h1 id="roadmap-title" className="text-3xl font-semibold tracking-tight sm:text-4xl">Implementation roadmap</h1>
            <p className="mt-3 max-w-lg text-sm leading-6 text-slate-300">
              See what’s implemented in TradeCore and what remains across {phases.length} phases.
            </p>
          </div>
          <div className="rounded-xl border border-white/15 bg-white/5 p-4 sm:p-5">
            <div className="flex h-2 gap-1 overflow-hidden rounded-full" aria-hidden="true">
              {statusCounts.map(({ label, count, bar }) => count > 0 && (
                <div key={label} className={bar} style={{ flexGrow: count, flexBasis: 0 }} />
              ))}
            </div>
            <dl className="mt-4 grid grid-cols-3 gap-2 text-xs text-slate-300">
              {statusCounts.map(({ label, count }) => (
                <div key={label} className="flex flex-col-reverse gap-1">
                  <dt>{label}</dt>
                  <dd className="text-2xl font-semibold tabular-nums text-white">{count}</dd>
                </div>
              ))}
            </dl>
          </div>
        </div>
      </section>

      <section aria-labelledby="roadmap-phases">
        <h2 id="roadmap-phases" className="mb-4 text-lg font-semibold tracking-tight">Delivery phases</h2>
        <ol className="grid grid-cols-1 gap-4 xl:grid-cols-2">
          {phases.map(({ title, status, delivered, remaining }, index) => {
            const { label, icon: Icon, badge } = statuses[status]
            return (
              <li key={title} className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs dark:border-slate-800 dark:bg-slate-900 sm:p-6">
                <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
                  <p className="text-xs font-semibold uppercase tracking-wider text-slate-600 dark:text-slate-400">
                    Phase {String(index + 1).padStart(2, '0')}
                  </p>
                  <span className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold ${badge}`}>
                    <Icon className="size-3.5" aria-hidden="true" />
                    {label}
                  </span>
                </div>
                <h3 className="mt-3 text-base font-semibold tracking-tight">{title}</h3>
                {delivered && (
                  <p className="mt-2 text-sm leading-6 text-slate-600 dark:text-slate-300">
                    {remaining && <strong className="font-semibold">Implemented. </strong>}
                    {delivered}
                  </p>
                )}
                {remaining && (
                  <p className={`mt-2 text-sm leading-6 text-slate-600 dark:text-slate-300 ${delivered ? 'border-t border-slate-100 pt-2 dark:border-slate-800' : ''}`}>
                    {delivered && <strong className="font-semibold">Remaining. </strong>}
                    {remaining}
                  </p>
                )}
              </li>
            )
          })}
        </ol>
      </section>
    </div>
  )
}
