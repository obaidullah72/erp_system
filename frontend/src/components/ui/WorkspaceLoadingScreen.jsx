import { CheckCircle2, ChevronRight, Circle, LoaderCircle, LockKeyhole } from 'lucide-react'
import RadialPulseLoader from './RadialPulseLoader'
import './WorkspaceLoadingScreen.css'

export default function WorkspaceLoadingScreen({
  stage = 'session', text = 'Checking your session…',
  description = 'Restoring access to your business workspace.',
}) {
  const activeStep = { session: 0, workspace: 1, ready: 2, complete: 3 }[stage] ?? 0
  const complete = stage === 'complete'
  const steps = ['Verifying session', 'Loading workspace', 'Ready to work']
  return <div className="workspace-loading-screen">
    <div className="workspace-loading-content">
      <header className="workspace-loading-brand">
        <img src="/brand-mark.svg" width="86" height="86" alt="" />
        <div className="workspace-loading-brand-copy"><p>TradeCore <span>ERP</span></p><span>Your business workspace</span></div>
      </header>
      <div className="workspace-loading-status" role="status" aria-live="polite" aria-busy={!complete}>
        <div className="workspace-loading-animation" aria-hidden="true">
          <Circle className="workspace-loading-ring" size={292} strokeWidth={0.16} />
          <Circle className="workspace-loading-inner-ring" size={208} strokeWidth={0.2} />
          {complete ? <CheckCircle2 className="workspace-loading-success" size={110} strokeWidth={1.4} /> : <>
            <Circle className="workspace-loading-spin" size={256} strokeWidth={0.9} strokeDasharray="18 13.4" />
            <RadialPulseLoader size={160} showText={false} decorative />
          </>}
        </div>
        <h1>{text}</h1>
        <p>{description}</p>
      </div>
      <ol className="workspace-loading-steps" aria-label="Sign-in progress">
        {steps.map((label, index) => {
          const state = index < activeStep ? 'complete' : index === activeStep ? 'current' : 'pending'
          const Icon = state === 'complete' ? CheckCircle2 : state === 'current' ? LoaderCircle : Circle
          return <li key={label} className={`workspace-loading-step is-${state}`} aria-current={state === 'current' ? 'step' : undefined}>
            <Icon size={26} aria-hidden="true" />
            <span>{label}<span className="sr-only">: {state}</span></span>
            {index < steps.length - 1 && <ChevronRight className="workspace-loading-chevron" size={20} aria-hidden="true" />}
          </li>
        })}
      </ol>
      <p className="workspace-loading-footer"><LockKeyhole size={19} aria-hidden="true" />Private workspace. Authorized access only.</p>
    </div>
  </div>
}
