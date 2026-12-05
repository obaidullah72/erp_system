import { accountingReports } from '../pages/accounting/reportDefinitions'
import definitions from './catalog.json'
import { masterDefinitions } from '../pages/master/definitions'
import { inventoryDefinitions } from '../pages/inventory/definitions'
export const resources = definitions.map((resource) => masterDefinitions[resource.id] ? { ...resource, master: true, status:'connected', writable:true, endpoint: masterDefinitions[resource.id].endpoint || '/'+resource.id } : inventoryDefinitions[resource.id] ? { ...resource, inventory: true, status:'connected', endpoint: inventoryDefinitions[resource.id].endpoint, writable: !!inventoryDefinitions[resource.id].form } : (resource.id === 'pos' || resource.id === 'batch-traceability' || accountingReports[resource.id]) ? { ...resource, status: 'connected' } : resource)
export const resourceById = Object.fromEntries(resources.map((resource) => [resource.id, resource]))
export const groups = ['Master data', 'Inventory', 'Purchases', 'Sales', 'Accounting', 'Manufacturing', 'Reports', 'Administration']
export const groupSlug = (name) => name.toLowerCase().replaceAll(' ', '-')
export const label = (value) => value.replaceAll('_', ' ').replace(/\b\w/g, (char) => char.toUpperCase())
