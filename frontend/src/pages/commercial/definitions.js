const field = (name, label, type = 'text', options, optional = false) => ({ name, label, type, options, optional })
const number = field('number', 'Note number')
const date = field('accounting_date', 'Posting date', 'date')
const reason = field('reason', 'Reason', 'textarea')

export const commercialNoteResource = {
  id: 'commercial-notes', title: 'Credit and debit notes', path: '/commercial-notes', readPermission: 'credit_debit:read',
}

export const commercialDefinitions = {
  'commercial-notes': {
    endpoint: '/commercial-notes', detail: true,
    columns: ['number', 'kind', 'accounting_date', 'net', 'tax', 'balance_change', 'unapplied', 'reason'],
    form: {
      path: '/commercial-notes', action: 'Post commercial note', permission: 'credit_debit:post',
      additionalPermission: 'accounting:post',
      initial: { invoice_type: 'sale', use_original_tax: 'no' },
      fieldsFor: ({ invoice_type }) => [
        field('invoice_type', 'Invoice type', 'select', [
          { value: 'sale', label: 'Sales invoice' }, { value: 'purchase', label: 'Supplier invoice' },
        ]),
        field('invoice_id', 'Posted invoice', 'reference', `/commercial-notes/invoice-options/${invoice_type || 'sale'}`),
        field('kind', 'Note type', 'select', ['credit', 'debit']), number, date, reason,
        field('net', 'Net adjustment', 'decimal'),
        field('adjustment_account_id', invoice_type === 'sale' ? 'Income adjustment account' : 'Expense adjustment account', 'reference', '/accounting/accounts'),
        field('use_original_tax', 'Apply original invoice tax', 'select', ['no', 'yes']),
        field('credit_account_id', 'Unapplied party credit account', 'reference', '/accounting/accounts', true),
      ],
      transform: ({ use_original_tax, ...values }) => ({ ...values, use_original_tax: use_original_tax === 'yes' }),
    },
  },
}

export function commercialActions(resource, record, can) {
  if (resource.id !== 'commercial-notes' || record.reverses_id || record.reversed_by_id ||
    !can('credit_debit:reverse') || !can('accounting:post')) return []
  return [{ action: 'Reverse commercial note', path: `/commercial-notes/${record.id}/reverse`, fields: [number, date, reason] }]
}
