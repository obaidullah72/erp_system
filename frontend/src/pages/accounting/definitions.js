const field = (name, label, type = 'text', options, optional = false) => ({ name, label, type, options, optional })
const reference = field('reference', 'Reference')
const memo = field('memo', 'Description')
const date = field('accounting_date', 'Accounting date', 'date')
const asOf = field('as_of', 'As of date', 'date')
const amount = field('amount', 'Amount', 'decimal')
const account = (name, label, optional = false) => field(name, label, 'reference', '/accounting/accounts', optional)
const mutation = (action, path, permission, fields, rest = {}) => ({ action, path, permission, fields, ...rest })

const accountForm = mutation('Save account', '/accounting/accounts', 'chart_of_accounts:create', [
  field('code', 'Account code'), field('name', 'Account name'),
  field('kind', 'Account type', 'select', ['asset', 'liability', 'equity', 'income', 'expense']),
  account('parent_id', 'Parent account', true),
  field('liquid_kind', 'Cash or bank classification', 'select', ['cash', 'bank'], true),
  field('cash_flow_category', 'Cash flow category', 'select', ['operating', 'investing', 'financing'], true),
  field('status', 'Status', 'select', ['active', 'inactive']),
], {
  initial: { status: 'active' },
  transform: ({ status, ...payload }) => ({ ...payload, active: status === 'active' }),
})

function validateJournal(payload) {
  let debits = 0n
  let credits = 0n
  function cents(value = '0') {
    if (!/^\d+(\.\d{1,2})?$/.test(value)) throw new Error('Use positive amounts with up to two decimals.')
    const [whole, fraction = ''] = value.split('.')
    return BigInt(whole) * 100n + BigInt(fraction.padEnd(2, '0'))
  }
  try {
    for (const line of payload.lines) {
      const debit = cents(line.debit)
      const credit = cents(line.credit)
      if ((debit > 0n) === (credit > 0n)) return 'Enter exactly one positive amount on each line.'
      debits += debit
      credits += credit
    }
  } catch (error) {
    return error.message
  }
  return debits === credits ? '' : 'Journal debits and credits must balance.'
}

const journalForm = mutation('Save journal draft', '/accounting/journals', 'accounting:create', [
  reference, memo, date, field('kind', 'Journal type', 'select', ['manual', 'opening']),
], {
  initial: { kind: 'manual' },
  lines: [account('account_id', 'Posting account'), field('debit', 'Debit', 'decimal', undefined, true),
    field('credit', 'Credit', 'decimal', undefined, true)],
  initialLines: [{}, {}],
  validate: validateJournal,
})
const reconciliationFields = [account('account_id', 'Cash or bank account'), asOf,
  field('statement_balance', 'Statement or counted balance', 'decimal'), memo]
const reconciliationColumns = ['account_id', 'as_of', 'statement_balance', 'expected_balance', 'difference', 'finalized']

export const accountingDefinitions = {
  accounts: {
    endpoint: '/accounting/accounts', columns: ['code', 'name', 'kind', 'parent_id', 'liquid_kind', 'cash_flow_category', 'active'],
    filters: [field('q', 'Search accounts')], form: accountForm, detail: true,
  },
  journals: {
    endpoint: '/accounting/journals', columns: ['reference', 'kind', 'memo', 'accounting_date', 'journal_id', 'reversal_id', 'reversal_reason'],
    form: journalForm, detail: true,
  },
  'fiscal-periods': {
    endpoint: '/accounting/periods', columns: ['name', 'starts_on', 'ends_on', 'closed'], detail: true,
    form: mutation('Save fiscal period', '/accounting/periods', 'chart_of_accounts:create', [
      field('name', 'Period name'), field('starts_on', 'Start date', 'date'), field('ends_on', 'End date', 'date'),
    ]),
  },
  advances: {
    endpoint: '/accounting/advances', columns: ['reference', 'direction', 'party_id', 'accounting_date', 'amount', 'applied', 'unapplied', 'reversed_on'], detail: true,
    form: mutation('Post party advance', '/accounting/advances', 'cash_bank:post', [
      reference, date, field('direction', 'Party type', 'select', ['customer', 'supplier']),
      field('party_id', 'Party', 'reference', '/accounting/advance-parties'),
      account('liquid_account_id', 'Cash or bank account'), account('advance_account_id', 'Advance control account'), amount,
    ], { additionalPermission: 'accounting:post' }),
  },
  'payment-allocations': {
    endpoint: '/accounting/advance-allocations', columns: ['advance_id', 'sale_id', 'supplier_invoice_id', 'accounting_date', 'amount', 'journal_id'],
  },
  'cash-bank-transfers': {
    endpoint: '/accounting/transfers', columns: ['reference', 'accounting_date', 'memo', 'journal_id'],
    form: mutation('Post transfer', '/accounting/transfers', 'cash_bank:post', [
      reference, memo, date, account('from_account_id', 'Sending account'), account('to_account_id', 'Receiving account'), amount,
    ], { additionalPermission: 'accounting:post' }),
  },
  expenses: {
    endpoint: '/expenses', columns: ['reference', 'accounting_date', 'memo', 'supplier_id', 'due_date', 'journal_id'], detail: true,
    form: mutation('Save expense draft', '/expenses', 'expenses:create', [
      reference, memo, date, account('expense_account_id', 'Expense category account'),
      account('payment_account_id', 'Cash, bank or payable account'), amount,
      field('supplier_id', 'Supplier for payable expense', 'reference', '/accounting/expense-suppliers', true),
      field('due_date', 'Supplier due date', 'date', undefined, true),
    ]),
  },
  'bank-imports': {
    endpoint: '/accounting/bank-imports', columns: ['reference', 'account_id', 'starts_on', 'ends_on', 'opening_balance', 'closing_balance'], detail: true,
    form: mutation('Import bank statement', '/accounting/bank-imports', 'cash_bank:create', [
      reference, account('account_id', 'Bank account'), field('starts_on', 'Opening date', 'date'),
      field('ends_on', 'Closing date', 'date'), field('opening_balance', 'Opening balance', 'decimal'),
      field('closing_balance', 'Closing balance', 'decimal'),
    ], { lines: [field('external_id', 'Bank transaction ID'), date, amount, field('description', 'Description')],
      allowEmptyLines: true, initialLines: [] }),
  },
  'bank-reconciliation': {
    endpoint: '/accounting/reconciliations', columns: reconciliationColumns, detail: true,
    form: mutation('Save reconciliation', '/accounting/reconciliations', 'cash_bank:create', [
      ...reconciliationFields, field('bank_import_id', 'Bank statement', 'reference', '/accounting/bank-imports', true),
    ]),
  },
  'cash-closing': {
    endpoint: '/accounting/cash-closings', columns: [...reconciliationColumns, 'adjustment_journal_id'],
    form: mutation('Post daily cash closing', '/accounting/cash-closings', 'cash_bank:approve', [
      ...reconciliationFields, account('variance_account_id', 'Variance income or expense account', true),
    ], { additionalPermission: 'accounting:post' }),
  },
}

export function accountingActions(resource, row, can) {
  const actions = []
  if (resource.id === 'advances' && Number(row.unapplied) > 0 && can('cash_bank:post') && can('accounting:post')) {
    actions.push({
      action: 'Post advance allocation', path: `/accounting/advances/${row.id}/allocate`,
      fields: [field('invoice_id', 'Eligible invoice', 'reference', `/accounting/advances/${row.id}/eligible-invoices`), date, amount],
      initial: { amount: row.unapplied },
    })
  }
  if (resource.id === 'advances' && !row.reversed_on && can('cash_bank:reverse') && can('accounting:post')) {
    const path = `/accounting/advances/${row.id}`
    for (const [index, allocation] of row.lines.entries()) {
      if (!allocation.reversed_on) actions.push({
        action: `Correct allocation ${index + 1}`, path: `${path}/allocations/${allocation.id}/correct`,
        fields: [date, field('reason', 'Correction reason'),
          field('replacement_invoice_id', 'Replacement invoice', 'reference', `${path}/eligible-invoices`, true)],
      })
    }
    if (!Number(row.applied)) actions.push({ action: 'Reverse advance', path: path + '/reverse',
      fields: [date, field('reason', 'Reversal reason')] })
  }
  if (resource.id === 'accounts' && can('chart_of_accounts:update')) {
    actions.push({ ...accountForm, action: 'Edit account', path: `/accounting/accounts/${row.id}`, method: 'patch',
      initial: { ...row, status: row.active ? 'active' : 'inactive' } })
  }
  if (resource.id === 'journals') {
    const path = `/accounting/journals/${row.id}`
    if (!row.journal_id && can('accounting:post')) actions.push({ action: 'Post journal', path: path + '/post', fields: [] })
    if (row.journal_id && !row.reversal_id && can('accounting:reverse') && can('accounting:post')) {
      actions.push({ action: 'Reverse journal', path: path + '/reverse', fields: [date, field('reason', 'Reversal reason')] })
    }
  }
  if (resource.id === 'expenses' && !row.journal_id && can('expenses:post') && can('accounting:post')) {
    actions.push({ action: 'Post expense', path: `/expenses/${row.id}/post`, fields: [] })
  }
  if (resource.id === 'fiscal-periods') {
    const path = `/accounting/periods/${row.id}`
    if (!row.closed && can('accounting:approve')) actions.push({ action: 'Close period', path: path + '/close', fields: [] })
    if (row.closed && can('accounting:reverse') && can('settings:update')) actions.push({ action: 'Reopen period', path: path + '/reopen', fields: [] })
  }
  if (resource.id === 'bank-reconciliation' && !row.finalized) {
    const path = `/accounting/reconciliations/${row.id}`
    if (row.bank_import_id && can('cash_bank:update')) actions.push({ action: 'Match bank transaction', path: path + '/matches',
      fields: [field('statement_line_id', 'Statement line ID'), field('journal_line_id', 'Ledger line ID')] })
    if (row.bank_import_id && can('cash_bank:update')) actions.push({
      action: 'Match transaction group', path: path + '/match-groups',
      fields: [field('statement_line_ids', 'Statement line IDs, one per line', 'textarea'),
        field('journal_line_ids', 'Ledger line IDs, one per line', 'textarea')],
      transform: (values) => Object.fromEntries(Object.entries(values).map(([key, value]) => [key, value.trim().split(/\s+/)])),
    })
    if (can('cash_bank:approve')) actions.push({ action: 'Finalize reconciliation', path: path + '/finalize', fields: [] })
  }
  return actions
}
