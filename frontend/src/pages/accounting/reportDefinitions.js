const statement = (name) => ({ endpoint: `/accounting/statements/${name}`, totals: true })
const ledger = (endpoint, account = true) => ({ endpoint, ledger: true, account, dateRange: true })
const parties = (kind) => ({
  endpoint: `/accounting/party-ledgers/${kind}`,
  party: `/accounting/party-options/${kind}`,
  aging: true,
})

export const accountingReports = {
  'general-ledger': ledger('/accounting/general-ledger'),
  'day-book': ledger('/accounting/general-ledger', false),
  'cash-book': ledger('/accounting/cash-bank-books/cash'),
  'bank-book': ledger('/accounting/cash-bank-books/bank'),
  'customer-ledgers': parties('customer'),
  'supplier-ledgers': parties('supplier'),
  receivables: { endpoint: '/accounting/receivables', aging: true },
  payables: { endpoint: '/accounting/payables', aging: true },
  aging: { endpoint: '/accounting/receivables', aging: true },
  'trial-balance': statement('trial-balance'),
  'profit-loss': { ...statement('profit-loss'), dateRange: true },
  'balance-sheet': statement('balance-sheet'),
  'cash-flow': { ...statement('cash-flow'), dateRange: true },
}
