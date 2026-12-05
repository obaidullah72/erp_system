import ManufacturingOverview, { BatchTraceability } from '../pages/manufacturing/ManufacturingOverview'
import { commercialNoteResource } from '../pages/commercial/definitions'
import PaymentReminders from '../pages/accounting/PaymentReminders'
import AccountingReport from '../pages/accounting/AccountingReport'
import { accountingReports } from '../pages/accounting/reportDefinitions'
import PosPage from '../pages/sales/PosPage'
import MasterListPage from '../pages/master/MasterListPage'
import MasterDetailPage from '../pages/master/MasterDetailPage'
import MasterEditorPage from '../pages/master/MasterEditorPage'
import { InventoryList, InventoryDetail, InventoryPolicy } from '../pages/inventory/InventoryPage'
import { inventoryDefinitions } from '../pages/inventory/definitions'
import { createBrowserRouter } from 'react-router-dom'
import DashboardLayout from '../layouts/DashboardLayout'
import AuthLayout from '../layouts/AuthLayout'
import ProtectedRoute from '../auth/ProtectedRoute'
import DashboardPage from '../pages/DashboardPage'
import LoginPage from '../pages/LoginPage'
import RoadmapPage from '../pages/RoadmapPage'
import NotFoundPage from '../pages/NotFoundPage'
import ErrorPage from '../pages/ErrorPage'
import ResourcePage from '../pages/workspaces/ResourcePage'
import DetailPage from '../pages/workspaces/DetailPage'
import DraftPage from '../pages/workspaces/DraftPage'
import GroupPage from '../pages/workspaces/GroupPage'
import AdminEditorPage from '../pages/admin/AdminEditorPage'
import SettingsPage from '../pages/admin/SettingsPage'
import WorkspaceLoadingScreen from '../components/ui/WorkspaceLoadingScreen'
import { resources, groups, groupSlug } from '../workspaces/catalog'
const resourceRoutes=resources.flatMap((resource)=>resource.id==='batch-traceability'?[{path:resource.path,element:<BatchTraceability/>}]:accountingReports[resource.id]?[{path:resource.path,element:<AccountingReport key={resource.id} resource={resource}/>}]:resource.id==='pos'?[{path:resource.path,element:<PosPage/>}]:resource.id==='business-settings'?[{path:resource.path,element:<SettingsPage/>}]:resource.inventory?[
  {path:resource.path,element:<InventoryList key={resource.id} resource={resource}/>},
  ...(inventoryDefinitions[resource.id].detail?[{path:resource.path+'/:id',element:<InventoryDetail key={resource.id} resource={resource}/>}]:[]),
]:[
  {path:resource.path,element:resource.master?<MasterListPage resource={resource}/>:<ResourcePage resource={resource}/>},
  ...(resource.writable?[{path:resource.path+'/new',element:resource.master?<MasterEditorPage resource={resource}/>:resource.status==='connected'?<AdminEditorPage resource={resource}/>:<DraftPage resource={resource}/>},{path:resource.path+'/:id/edit',element:resource.master?<MasterEditorPage resource={resource}/>:resource.status==='connected'?<AdminEditorPage resource={resource}/>:<DraftPage resource={resource}/>}]:[]),
  {path:resource.path+'/:id',element:resource.master?<MasterDetailPage resource={resource}/>:<DetailPage resource={resource}/>},
])
export const router=createBrowserRouter([
  {element:<AuthLayout/>,errorElement:<ErrorPage/>,children:[{path:'/login',element:<LoginPage/>}]},
  {element:<ProtectedRoute/>,hydrateFallbackElement:<WorkspaceLoadingScreen text="Loading workspace…"/>,errorElement:<ErrorPage/>,children:[{element:<DashboardLayout/>,children:[
    {path:'/',element:<DashboardPage/>},
    ...groups.map((group)=>({path:'/workspace/'+groupSlug(group),element:<GroupPage group={group}/>})),
    ...resourceRoutes,
    {path:'/inventory-policy',element:<InventoryPolicy/>},
    {path:'/system',lazy:async()=>({Component:(await import('../pages/SystemStatusPage')).default})},
    {path:'/production-calendar',element:<ManufacturingOverview/>},
    {path:'/daily-production',element:<ManufacturingOverview daily/>},
    {path:'/commercial-notes',element:<InventoryList resource={commercialNoteResource}/>},
    {path:'/commercial-notes/:id',element:<InventoryDetail resource={commercialNoteResource}/>},
    {path:'/payment-reminders',element:<PaymentReminders/>},
    {path:'/roadmap',element:<RoadmapPage/>},
    {path:'*',element:<NotFoundPage/>},
  ]}]},
])
