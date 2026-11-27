import { useEffect, useMemo, useRef, useState, type CSSProperties, type FormEvent } from 'react'
import {
  Activity, ArrowRight, Bell, BedDouble, Check, CheckCircle2,
  ChevronDown, CircleHelp, Clock3, Command, FileCheck2, FileText, LayoutDashboard, Menu,
  MoreHorizontal, Plus, Send, ShieldCheck, Sparkles, Users,
  Waves, X, Zap,
} from 'lucide-react'

type ForecastDay = { day: string; demand: number; capacity: number; utilization?: number }
type Agent = { name: string; detail: string; state: 'complete' | 'running' | 'queued' | 'skipped' | 'idle'; time: string }
type Approval = { id: string; title: string; note: string; priority?: 'High' | 'Medium' | 'Low'; submitted: string; status?: string }
type Policy = { citation: string; section_id: string; title: string; body: string; category?: string; source?: string; tags?: string[] }
type PolicyHit = { citation: string; excerpt: string; relevance?: number }
type AuditItem = { approval_id: string; event: string; reviewer?: string; occurred_at: string }
type Overview = {
  summary?: { hospitals?: number; occupied_beds?: number; total_beds?: number; occupancy_rate?: number; admissions_today?: number; staffing_coverage?: number; admissions_7d?: number; discharges_7d?: number; projected_occupied_beds?: number; projected_shortage?: number; demand_to_capacity_pct?: number; pressure_level?: string }
  forecast?: ForecastDay[]
  agents?: Agent[]
  approvals?: Approval[]
  workflowId?: string
  workflowNotice?: string
  auditLog?: AuditItem[]
}
type ChatItem = { role: 'user' | 'assistant'; text: string; citations?: string[] }

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')
const fallbackForecast: ForecastDay[] = [
  { day: 'Today', demand: 425, capacity: 500 }, { day: 'Thu', demand: 438, capacity: 500 },
  { day: 'Fri', demand: 451, capacity: 500 }, { day: 'Sat', demand: 469, capacity: 500 },
  { day: 'Sun', demand: 480, capacity: 500 }, { day: 'Mon', demand: 462, capacity: 500 },
  { day: 'Tue', demand: 448, capacity: 500 },
]
const fallbackAgents: Agent[] = []
const nav = [
  { label: 'Command center', icon: LayoutDashboard }, { label: 'Capacity planning', icon: BedDouble },
  { label: 'Workforce', icon: Users }, { label: 'Knowledge', icon: FileText },
]

function formatNumber(value: number) { return new Intl.NumberFormat('en-US').format(value) }

function shortDay(value: string) {
  const parsed = new Date(value)
  return Number.isNaN(parsed.getTime()) ? value : parsed.toLocaleDateString('en-US', { weekday: 'short' })
}

function normalizeAgents(entries: Array<Record<string, any>>): Agent[] {
  return entries.map((agent) => {
    const status = String(agent.state ?? agent.status ?? '').toLowerCase()
    const state: Agent['state'] = status.includes('complete') || status === 'done' || status === 'success' ? 'complete' : status === 'skipped' ? 'skipped' : status === 'idle' ? 'idle' : status.includes('run') || status.includes('progress') ? 'running' : 'queued'
    return {
      name: agent.agent ?? agent.name ?? agent.step ?? 'Operations agent',
      detail: agent.detail ? `${agent.name ? `${agent.name} · ` : ''}${agent.detail}` : agent.task ?? agent.message ?? agent.output ?? 'Workflow step reported',
      state,
      time: agent.time ?? agent.timestamp ?? agent.updated_at ?? '—',
    }
  })
}

function normalizeOverview(raw: Record<string, any>): Overview {
  const source = raw.summary ?? {}
  const summary = {
    hospitals: source.hospitals ?? source.facility_count,
    occupied_beds: source.occupied_beds,
    total_beds: source.total_beds ?? source.staffed_beds,
    occupancy_rate: source.occupancy_rate ?? source.demand_to_capacity_pct,
    admissions_today: source.admissions_today,
    staffing_coverage: source.staffing_coverage,
    admissions_7d: source.admissions_7d,
    discharges_7d: source.discharges_7d,
    projected_occupied_beds: source.projected_occupied_beds,
    projected_shortage: source.projected_shortage,
    demand_to_capacity_pct: source.demand_to_capacity_pct,
    pressure_level: source.pressure_level,
  }
  const forecast = (raw.forecast ?? []).map((point: Record<string, any>) => ({
    day: point.day ?? shortDay(point.date ?? ''),
    demand: point.demand ?? point.projected_occupied_beds ?? 0,
    capacity: point.capacity ?? source.staffed_beds ?? 500,
    utilization: point.utilization_pct,
  }))
  const traceEntries = Array.isArray(raw.trace) ? raw.trace : Array.isArray(raw.latest_trace) ? raw.latest_trace : Array.isArray(raw.trace?.steps) ? raw.trace.steps : []
  const agents = normalizeAgents(traceEntries.length ? traceEntries : raw.agents ?? [])
  const approvals = (raw.approvals ?? []).map((approval: Record<string, any>) => ({
    id: String(approval.id), title: approval.title ?? 'Operational action for review',
    note: approval.note ?? approval.recommendation ?? 'Recommendation for manager review',
    priority: approval.priority, submitted: approval.submitted ?? approval.updated_at ?? 'Awaiting review', status: approval.status,
  }))
  return { summary, forecast, agents, approvals, workflowId: raw.latest_workflow?.workflow_id, workflowNotice: raw.latest_workflow?.workflow_notice, auditLog: raw.audit_log ?? [] }
}

export default function App() {
  const [overview, setOverview] = useState<Overview>({})
  const [apiState, setApiState] = useState<'loading' | 'connected' | 'demo'>('loading')
  const [retryCount, setRetryCount] = useState(0)
  const [activeNav, setActiveNav] = useState('Command center')
  const [mobileMenu, setMobileMenu] = useState(false)
  const [admissions, setAdmissions] = useState(120)
  const [discharges, setDischarges] = useState(65)
  const [staffedBeds, setStaffedBeds] = useState(0)
  const [scenarioResult, setScenarioResult] = useState<{ demand: number; capacity: number; utilization: number; shortage: number } | null>(null)
  const [scenarioDirty, setScenarioDirty] = useState(false)
  const [scenarioOpen, setScenarioOpen] = useState(false)
  const [scenarioSaving, setScenarioSaving] = useState(false)
  const [scenarioError, setScenarioError] = useState('')
  const [approvals, setApprovals] = useState<Approval[]>([])
  const [auditLog, setAuditLog] = useState<AuditItem[]>([])
  const [decisionIds, setDecisionIds] = useState<string[]>([])
  const [chat, setChat] = useState<ChatItem[]>([
    { role: 'assistant', text: 'I can help explore the synthetic hospital operations scenario. Ask about capacity, the seven-day outlook, or sample policy guidance.' },
  ])
  const [message, setMessage] = useState('')
  const [chatLoading, setChatLoading] = useState(false)
  const [policies, setPolicies] = useState<Policy[]>([])
  const [policyState, setPolicyState] = useState<'idle' | 'loading' | 'connected' | 'offline'>('idle')
  const [policyRetryCount, setPolicyRetryCount] = useState(0)
  const [policyQuery, setPolicyQuery] = useState('')
  const [policyAnswer, setPolicyAnswer] = useState('')
  const [policyHits, setPolicyHits] = useState<PolicyHit[]>([])
  const [policySearchLoading, setPolicySearchLoading] = useState(false)
  const [policySearchError, setPolicySearchError] = useState('')
  const [requiredAssignments, setRequiredAssignments] = useState(50)
  const [availableAssignments, setAvailableAssignments] = useState(46)
  const chatEndRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    let cancelled = false
    fetch(`${API_BASE}/api/overview`)
      .then((response) => { if (!response.ok) throw new Error('API unavailable'); return response.json() as Promise<Record<string, any>> })
      .then((raw) => { if (!cancelled) { const data = normalizeOverview(raw); setOverview(data); setApprovals(data.approvals ?? []); setAuditLog(data.auditLog ?? []); if (data.summary?.admissions_7d !== undefined) setAdmissions(data.summary.admissions_7d); if (data.summary?.discharges_7d !== undefined) setDischarges(data.summary.discharges_7d); setApiState('connected') } })
      .catch(() => { if (!cancelled) setApiState('demo') })
    return () => { cancelled = true }
  }, [retryCount])

  useEffect(() => {
    if (activeNav !== 'Knowledge') return
    let cancelled = false
    setPolicyState('loading')
    fetch(`${API_BASE}/api/policies`)
      .then((response) => { if (!response.ok) throw new Error('Policy API unavailable'); return response.json() as Promise<{ policies?: Policy[] }> })
      .then((data) => { if (!cancelled) { setPolicies(data.policies ?? []); setPolicyState('connected') } })
      .catch(() => { if (!cancelled) setPolicyState('offline') })
    return () => { cancelled = true }
  }, [activeNav, policyRetryCount])

  useEffect(() => { chatEndRef.current?.scrollIntoView({ behavior: 'smooth' }) }, [chat])

  useEffect(() => { window.scrollTo({ top: 0, behavior: 'smooth' }) }, [activeNav])

  const summary = overview.summary ?? {}
  const occupied = summary.occupied_beds ?? 425
  const totalBeds = summary.total_beds ?? 500
  const calculatedDemand = Math.max(0, occupied + admissions - discharges)
  const projectedDemand = scenarioResult?.demand ?? (!scenarioDirty ? summary.projected_occupied_beds ?? calculatedDemand : calculatedDemand)
  const effectiveCapacity = scenarioResult?.capacity ?? totalBeds + staffedBeds
  const utilization = scenarioResult?.utilization ?? (!scenarioDirty ? summary.demand_to_capacity_pct ?? Math.round((projectedDemand / effectiveCapacity) * 100) : Math.round((projectedDemand / effectiveCapacity) * 100))
  const shortage = scenarioResult?.shortage ?? (!scenarioDirty ? summary.projected_shortage ?? Math.max(0, projectedDemand - effectiveCapacity) : Math.max(0, projectedDemand - effectiveCapacity))
  const baseForecast = overview.forecast?.length ? overview.forecast : fallbackForecast
  const forecast = scenarioDirty && baseForecast.length ? baseForecast.map((point, index) => index === baseForecast.length - 1 ? { ...point, demand: projectedDemand, capacity: effectiveCapacity } : point) : baseForecast
  const agents = overview.agents?.length ? overview.agents : fallbackAgents
  const pendingApprovals = approvals.filter((approval) => !decisionIds.includes(approval.id) && (!approval.status || /pending|review|awaiting/i.test(approval.status)))

  const line = useMemo(() => {
    const values = forecast.map((point) => point.demand)
    const min = Math.min(...values) - 16
    const max = Math.max(...values, effectiveCapacity) + 12
    const range = Math.max(1, max - min)
    const coords = values.map((value, index) => ({
      x: 12 + index * (376 / Math.max(1, values.length - 1)),
      y: 168 - ((value - min) / range) * 120,
    }))
    return coords.map((point, index) => `${index === 0 ? 'M' : 'L'}${point.x},${point.y}`).join(' ')
  }, [forecast, effectiveCapacity])
  const area = `${line} L388,180 L12,180 Z`
  const chartValues = forecast.map((point) => point.demand)
  const chartMin = Math.min(...chartValues) - 16
  const chartMax = Math.max(...chartValues, effectiveCapacity) + 12
  const capacityY = 168 - ((effectiveCapacity - chartMin) / Math.max(1, chartMax - chartMin)) * 120
  const peakIndex = chartValues.indexOf(Math.max(...chartValues))
  const peakX = 12 + peakIndex * (376 / Math.max(1, forecast.length - 1))
  const peakY = 168 - ((chartValues[peakIndex] - chartMin) / Math.max(1, chartMax - chartMin)) * 120
  const chartTicks = [0, 1, 2, 3].map((index) => Math.round((chartMax - (chartMax - chartMin) * index / 3) / 10) * 10)

  function exportReport() {
    const rows = [
      ['HealthIntel AI operational summary', new Date().toISOString()],
      ['Data mode', apiState === 'connected' ? 'API connected; synthetic dataset' : 'Synthetic demo fallback'],
      ['Facilities', summary.hospitals ?? 'Not available'],
      ['Occupied beds', occupied],
      ['Baseline staffed beds', totalBeds],
      ['Scenario staffed beds', effectiveCapacity],
      ['Projected occupied beds', projectedDemand],
      ['Demand to capacity percent', utilization],
      ['Projected bed shortage', shortage],
      [],
      ['Forecast day', 'Projected occupied beds', 'Scenario staffed capacity', 'Utilization percent'],
      ...forecast.map((point, index) => [point.day, point.demand, index === forecast.length - 1 && scenarioDirty ? effectiveCapacity : point.capacity, point.utilization ?? '']),
    ]
    const csv = rows.map((row) => row.map((cell) => `"${String(cell ?? '').replaceAll('"', '""')}"`).join(',')).join('\n')
    const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }))
    const link = document.createElement('a')
    link.href = url
    link.download = `healthintel-operations-${new Date().toISOString().slice(0, 10)}.csv`
    link.click()
    URL.revokeObjectURL(url)
  }

  async function searchPolicies(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const query = policyQuery.trim()
    if (!query || policySearchLoading) return
    setPolicySearchLoading(true)
    setPolicySearchError('')
    setPolicyAnswer('')
    setPolicyHits([])
    try {
      const response = await fetch(`${API_BASE}/api/copilot`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ message: query }),
      })
      if (!response.ok) throw new Error('Policy retrieval is unavailable')
      const data = await response.json() as { answer?: string; citations?: Array<{ citation?: string; excerpt?: string; relevance?: number }>; trace?: Array<Record<string, any>>; workflow_id?: string; workflow_notice?: string }
      setPolicyAnswer(data.answer ?? 'No answer returned. Review the policy sections below.')
      setPolicyHits((data.citations ?? []).map((item) => ({ citation: item.citation ?? 'Sample policy source', excerpt: item.excerpt ?? '', relevance: item.relevance })))
      if (data.trace?.length) setOverview((current) => ({ ...current, agents: normalizeAgents(data.trace!), workflowId: data.workflow_id, workflowNotice: data.workflow_notice }))
    } catch {
      setPolicySearchError('Policy search needs the local demo API. No policy text is being shown as authoritative while the API is offline.')
    } finally { setPolicySearchLoading(false) }
  }

  async function submitMessage(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const text = message.trim()
    if (!text || chatLoading) return
    setChat((items) => [...items, { role: 'user', text }])
    setMessage('')
    setChatLoading(true)
    try {
      const response = await fetch(`${API_BASE}/api/copilot`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ message: text }),
      })
      if (!response.ok) throw new Error('API unavailable')
      const data = await response.json() as { answer?: string; message?: string; response?: string; citations?: Array<string | { title?: string; source?: string; citation?: string }>; trace?: Array<Record<string, any>> | { steps?: Array<Record<string, any>> }; workflow_id?: string; workflow_notice?: string }
      setChat((items) => [...items, { role: 'assistant', text: data.answer ?? data.response ?? data.message ?? 'I completed the request. Please review the supporting evidence before acting.', citations: data.citations?.map((citation) => typeof citation === 'string' ? citation : (citation as { citation?: string; title?: string; source?: string }).citation ?? (citation as { title?: string }).title ?? (citation as { source?: string }).source ?? 'Source') }])
      const returnedTrace = Array.isArray(data.trace) ? data.trace : data.trace?.steps
      if (returnedTrace?.length) setOverview((current) => ({ ...current, agents: normalizeAgents(returnedTrace), workflowId: data.workflow_id, workflowNotice: data.workflow_notice }))
      setApiState('connected')
    } catch {
      setApiState('demo')
      setChat((items) => [...items, { role: 'assistant', text: `Demo response: projected demand is ${formatNumber(projectedDemand)} beds against ${formatNumber(effectiveCapacity)} staffed beds (${utilization}% utilization). ${shortage > 0 ? `The scenario shows a ${shortage}-bed gap.` : 'The scenario remains within modeled capacity.'} This is an operational estimate using synthetic data; review the assumptions before acting.` }])
    } finally { setChatLoading(false) }
  }

  async function runScenario() {
    setScenarioError('')
    setScenarioSaving(true)
    try {
      const response = await fetch(`${API_BASE}/api/scenarios`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ admissions, discharges, staffed_beds: staffedBeds }),
      })
      if (!response.ok) {
        let detail = `HTTP ${response.status}`
        try { const errorBody = await response.json() as { detail?: string }; if (errorBody.detail) detail = errorBody.detail } catch { /* response may be empty */ }
        throw new Error(detail)
      }
      const payload = await response.json() as { result?: Record<string, number>; data_notice?: string }
      const result = payload.result ?? {}
      const demand = result.projected_occupied_beds ?? projectedDemand
      const capacity = result.total_staffed_capacity ?? effectiveCapacity
      setScenarioResult({ demand, capacity, utilization: result.demand_to_capacity_pct ?? Math.round(demand / Math.max(1, capacity) * 100), shortage: result.projected_shortage ?? Math.max(0, demand - capacity) })
      setScenarioDirty(true)
      setApiState('connected')
      setScenarioOpen(false)
    } catch (error) {
      const reason = error instanceof Error ? error.message : 'Unable to reach the local API'
      setScenarioError(`API calculation failed: ${reason}. Your inputs are unchanged. Apply the local synthetic estimate or retry.`)
    } finally { setScenarioSaving(false) }
  }

  function applyLocalScenario() {
    setScenarioError('')
    setScenarioResult(null)
    setScenarioDirty(true)
    setScenarioOpen(false)
  }

  async function decide(approval: Approval, decision: 'approve' | 'reject') {
    try {
      const response = await fetch(`${API_BASE}/api/approvals/${approval.id}`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ decision, reviewer: 'Operations Director' }),
      })
      if (!response.ok) throw new Error('API unavailable')
      setDecisionIds((ids) => [...ids, approval.id])
      const refreshed = await fetch(`${API_BASE}/api/overview`)
      if (refreshed.ok) {
        const current = normalizeOverview(await refreshed.json() as Record<string, any>)
        setApprovals(current.approvals ?? [])
        setAuditLog(current.auditLog ?? [])
      }
      setApiState('connected')
    } catch { setApiState('demo') }
  }

  const pageSubtitles: Record<string, string> = {
    'Command center': 'Here’s the operational pulse across your network today.',
    'Capacity planning': 'Review the seven-day synthetic outlook and explore capacity scenarios.',
    Workforce: 'Use clearly labeled assumptions to explore shift assignment coverage.',
    Knowledge: 'Search the fictional sample operations policies and inspect their citations.',
    'Agent activity': 'Inspect the deterministic workflow steps from the latest Copilot request.',
    Approvals: 'Review advisory recommendations and the recorded human decision history.',
  }
  const workforceGap = Math.max(0, requiredAssignments - availableAssignments)
  const workforceCoverage = requiredAssignments > 0 ? Math.round((availableAssignments / requiredAssignments) * 100) : null

  return (
    <div className="app-shell">
      <aside className={`sidebar ${mobileMenu ? 'sidebar-open' : ''}`}>
        <div className="brand"><div className="brand-mark"><Waves size={20} strokeWidth={2.6} /></div><div><div className="brand-name">healthintel<span>ai</span></div><div className="brand-caption">OPERATIONS INTELLIGENCE</div></div><button className="icon-button close-menu" onClick={() => setMobileMenu(false)} aria-label="Close navigation"><X size={18} /></button></div>
        <div className="workspace-switch"><div className="workspace-avatar">NC</div><div className="workspace-text"><strong>Northstar Care</strong><span>Regional network</span></div><ChevronDown size={15} /></div>
        <div className="nav-label">WORKSPACE</div>
        <nav className="nav-list" aria-label="Main navigation">{nav.map(({ label, icon: Icon }) => <button key={label} className={`nav-item ${activeNav === label ? 'active' : ''}`} onClick={() => { setActiveNav(label); setMobileMenu(false) }}><Icon size={18} /><span>{label}</span>{label === 'Capacity planning' && <span className="nav-dot" />}</button>)}</nav>
        <div className="nav-label tools-label">INTELLIGENCE</div>
        <button className={`nav-item ${activeNav === 'Agent activity' ? 'active' : ''}`} onClick={() => { setActiveNav('Agent activity'); setMobileMenu(false) }}><Activity size={18} /><span>Agent activity</span><span className="nav-count">{agents.length}</span></button>
        <button className={`nav-item ${activeNav === 'Approvals' ? 'active' : ''}`} onClick={() => { setActiveNav('Approvals'); setMobileMenu(false) }}><ShieldCheck size={18} /><span>Approvals</span>{pendingApprovals.length > 0 && <span className="nav-count alert-count">{pendingApprovals.length}</span>}</button>
        <div className="sidebar-bottom"><div className="help-card"><div className="help-icon"><CircleHelp size={16} /></div><div><strong>Need a hand?</strong><span>Explore the workspace guide</span></div><ArrowRight size={15} /></div><div className="profile-row"><div className="profile-avatar">JM</div><div className="profile-copy"><strong>Jordan Miller</strong><span>Operations Director</span></div><MoreHorizontal size={19} /></div></div>
      </aside>

      <main className="main-area">
        <header className="topbar"><div className="topbar-left"><button className="icon-button menu-button" onClick={() => setMobileMenu(true)} aria-label="Open navigation"><Menu size={19} /></button><span className="breadcrumb-muted">Workspace</span><span className="breadcrumb-slash">/</span><span className="breadcrumb-current">{activeNav}</span></div><div className="topbar-right"><div className={`data-mode ${apiState === 'connected' ? 'live' : ''}`}><span className="status-dot" />{apiState === 'connected' ? 'Connected' : apiState === 'loading' ? 'Connecting' : 'Demo mode'}</div><button className="icon-button top-notification" aria-label="Notifications"><Bell size={18} /><i /></button><div className="top-avatar">JM</div></div></header>
        <div className="page-content">
          <section className="page-heading"><div><div className="eyebrow"><span className="eyebrow-line" /> {new Date().toLocaleDateString('en-US', { weekday: 'long', month: 'long', day: 'numeric' }).toUpperCase()}</div><h1>{activeNav === 'Command center' ? 'Good morning, Jordan' : activeNav}{activeNav === 'Command center' && <span className="wave-emoji">✳</span>}</h1><p className="heading-subtitle">{pageSubtitles[activeNav] ?? 'HealthIntel operational decision support.'}</p></div>{(activeNav === 'Command center' || activeNav === 'Capacity planning') && <div className="heading-actions">{activeNav === 'Command center' && <button className="secondary-button" onClick={exportReport}><FileText size={16} /> Export report</button>}<button className="primary-button" onClick={() => setScenarioOpen(true)}><Plus size={17} /> New scenario</button></div>}</section>

          <div className="demo-banner"><Sparkles size={15} /><span><strong>{apiState === 'connected' ? 'Local demo API connected' : apiState === 'loading' ? 'Connecting to local demo API' : 'Interactive demo'}</strong> · Synthetic hospital data only; no real patient or hospital records.</span>{apiState !== 'connected' && <button onClick={() => { setApiState('loading'); setRetryCount((count) => count + 1) }}>Retry connection</button>}</div>

          {activeNav === 'Command center' && <div className="dashboard-view">
          <section className="kpi-grid" aria-label="Network summary">
            <article className="kpi-card"><div className="kpi-top"><span>Facilities</span><span className="kpi-icon teal-icon"><LayoutDashboard size={17} /></span></div><div className="kpi-value">{summary.hospitals ?? '—'}<small className="unit-label">sites</small></div><div className="kpi-foot"><span>Hospital network</span><span className="kpi-foot-note">{apiState === 'connected' ? 'API data' : 'Synthetic demo'}</span></div></article>
            <article className="kpi-card"><div className="kpi-top"><span>Occupied beds</span><span className="kpi-icon blue-icon"><BedDouble size={17} /></span></div><div className="kpi-value">{formatNumber(occupied)}<small className="unit-label">beds</small></div><div className="kpi-foot"><span>Current reported occupancy</span></div></article>
            <article className="kpi-card"><div className="kpi-top"><span>Baseline staffed capacity</span><span className="kpi-icon violet-icon"><Users size={17} /></span></div><div className="kpi-value">{formatNumber(totalBeds)}<small className="unit-label">beds</small></div><div className="kpi-foot"><span>Baseline synthetic capacity</span></div></article>
            <article className="kpi-card"><div className="kpi-top"><span>Scenario bed gap estimate</span><span className="kpi-icon amber-icon"><Activity size={17} /></span></div><div className="kpi-value">{formatNumber(shortage)}<small className="unit-label">beds</small></div><div className="kpi-foot"><span>{utilization}% demand to capacity</span><span className="kpi-foot-note">{summary.pressure_level ?? 'Scenario estimate'}</span></div></article>
          </section>

          <nav className="quick-links" aria-label="Command center shortcuts"><span>Explore workspace</span><button onClick={() => setActiveNav('Capacity planning')}><BedDouble size={14}/> Capacity planning <ArrowRight size={13}/></button><button onClick={() => setActiveNav('Workforce')}><Users size={14}/> Workforce <ArrowRight size={13}/></button><button onClick={() => setActiveNav('Knowledge')}><FileText size={14}/> Sample policies <ArrowRight size={13}/></button><button onClick={() => setActiveNav('Agent activity')}><Activity size={14}/> Workflow trace <ArrowRight size={13}/></button><button onClick={() => setActiveNav('Approvals')}><ShieldCheck size={14}/> Approvals <ArrowRight size={13}/></button></nav>

          <section className="overview-grid">
            <article className="panel forecast-panel"><div className="panel-header"><div><div className="section-kicker">CAPACITY OUTLOOK · SCENARIO VIEW</div><h2>Demand vs. scenario staffed capacity</h2></div><button className="period-select">Next 7 days <ChevronDown size={14} /></button></div><div className="chart-summary"><div><span className="chart-number">{formatNumber(projectedDemand)}</span><span className="chart-caption">projected occupied beds</span></div><div className="chart-divider"/><div><span className="chart-number secondary-number">{formatNumber(effectiveCapacity)}</span><span className="chart-caption">scenario staffed capacity</span></div><div className="chart-state"><span className="mini-status" /> {shortage > 0 ? 'Capacity gap projected' : utilization >= 90 ? 'Elevated pressure' : 'Within staffed capacity'}</div></div><div className="chart-wrap"><div className="chart-axis">{chartTicks.map((tick, index) => <span key={`${tick}-${index}`}>{tick}</span>)}</div><div className="chart-svg-wrap"><svg viewBox="0 0 400 205" preserveAspectRatio="none" className="capacity-chart" role="img" aria-label="Seven-day synthetic demand compared with scenario staffed capacity"><defs><linearGradient id="demandFill" x1="0" x2="0" y1="0" y2="1"><stop offset="0%" stopColor="#17a88a" stopOpacity=".16"/><stop offset="100%" stopColor="#17a88a" stopOpacity="0"/></linearGradient></defs><line x1="12" y1="48" x2="388" y2="48" className="grid-line"/><line x1="12" y1="88" x2="388" y2="88" className="grid-line"/><line x1="12" y1="128" x2="388" y2="128" className="grid-line"/><line x1="12" y1="168" x2="388" y2="168" className="grid-line"/><path d={area} fill="url(#demandFill)"/><line x1="12" y1={capacityY} x2="388" y2={capacityY} className="capacity-line"/><path d={line} className="demand-line"/><circle cx={peakX} cy={peakY} r="4" className="peak-dot"/></svg><div className="chart-x-axis">{forecast.map((point, index) => <span key={`${point.day}-${index}`}>{point.day}</span>)}</div></div></div><div className="chart-legend"><span><i className="legend-demand"/> Projected demand</span><span><i className="legend-capacity"/> Scenario staffed capacity</span><span className="chart-source">Scenario view: final day uses current inputs; earlier days are baseline · synthetic data</span></div></article>

            <article className="panel pressure-panel"><div className="panel-header"><div><div className="section-kicker">CAPACITY SCENARIO</div><h2>Capacity pressure</h2></div><button className="more-button" aria-label="More options"><MoreHorizontal size={19} /></button></div><div className="pressure-ring" style={{ '--progress': `${Math.min(100, utilization)}%` } as CSSProperties}><div className="ring-inner"><strong>{utilization}<small>%</small></strong><span>utilization</span></div></div><div className="pressure-callout"><div className="callout-icon"><Zap size={16} /></div><div><strong>{shortage > 0 ? `${shortage} bed gap projected` : utilization >= 90 ? 'Elevated capacity pressure' : 'Within modeled capacity'}</strong><span>{scenarioDirty ? 'Scenario calculation · synthetic inputs' : summary.pressure_level ?? 'Scenario calculation · synthetic inputs'}</span></div></div><div className="scenario-details"><div><span>Admissions · next 7 days</span><strong>{admissions}</strong></div><div><span>Discharges · next 7 days</span><strong>{discharges}</strong></div><div><span>Additional staffed beds</span><strong>{staffedBeds}</strong></div></div><button className="text-button" onClick={() => setScenarioOpen(true)}>Adjust scenario <ArrowRight size={15}/></button></article>
          </section>

          <section className="lower-grid"><article className="panel agent-panel"><div className="panel-header"><div><div className="section-kicker">WORKFLOW TRACE</div><h2>Agent activity</h2></div><button className="text-button compact-button" onClick={() => setActiveNav('Agent activity')}>View trace <ArrowRight size={14}/></button></div><div className="agent-list">{agents.length ? agents.slice(0, 4).map((agent, index) => <div className="agent-row" key={`${agent.name}-${index}`}><div className={`agent-state ${agent.state}`}>{agent.state === 'complete' ? <Check size={13}/> : agent.state === 'running' ? <span className="spin-dot"/> : <Clock3 size={13}/>}</div><div className="agent-copy"><strong>{agent.name}</strong><span>{agent.detail}</span></div><span className={`agent-status ${agent.state}`}>{agent.state === 'complete' ? 'Completed' : agent.state === 'running' ? 'Working' : agent.state === 'skipped' ? 'Skipped' : agent.state === 'idle' ? 'Idle' : 'Queued'}</span><span className="agent-time">{agent.time}</span></div>) : <div className="empty-approvals">Agent trace will appear here when a workflow runs.</div>}</div><div className="trace-footer"><div className="trace-check"><CheckCircle2 size={15}/> {agents.length} workflow steps</div><span>Workflow trace</span><button className="icon-button tiny-button" aria-label="Open workflow"><ArrowRight size={15}/></button></div></article>

            <article className="panel approvals-panel"><div className="panel-header"><div><div className="section-kicker">HUMAN REVIEW</div><h2>Action approvals <span className="approval-badge">{pendingApprovals.length}</span></h2></div><button className="text-button compact-button" onClick={() => setActiveNav('Approvals')}>View all <ArrowRight size={14}/></button></div><div className="approval-list">{pendingApprovals.length ? pendingApprovals.slice(0, 2).map((approval) => <div className="approval-row" key={approval.id}><div className={`priority-rail ${approval.priority?.toLowerCase() ?? 'neutral'}`}/><div className="approval-copy"><div className="approval-title-line"><strong>{approval.title}</strong><span className={`priority-tag ${approval.priority?.toLowerCase() ?? 'neutral'}`}>{approval.priority ?? 'Review'}</span></div><span>{approval.note} <i>·</i> {approval.submitted}</span><div className="approval-actions"><button className="approve-button" disabled={apiState !== 'connected'} onClick={() => void decide(approval, 'approve')}><Check size={13}/> Approve</button><button className="reject-button" disabled={apiState !== 'connected'} onClick={() => void decide(approval, 'reject')}>Decline</button></div></div></div>) : <div className="empty-approvals"><CheckCircle2 size={17}/> {apiState === 'connected' ? 'No pending approvals from the API.' : 'Demo mode: approvals are disabled until the API connects.'}</div>}</div><div className="audit-note"><ShieldCheck size={14}/> {apiState === 'connected' ? 'API decisions are logged; no operational action is executed.' : 'Approval actions are disabled in demo mode.'}</div></article></section>

          <section className="copilot-panel"><div className="copilot-head"><div className="copilot-emblem"><Sparkles size={17}/></div><div><div className="copilot-title">HealthIntel Copilot <span className="beta-pill">PREVIEW</span></div><span className="copilot-subtitle">Ask about operations, trends, or policies</span></div><div className="copilot-privacy"><ShieldCheck size={14}/> Synthetic data</div></div><div className="chat-messages">{chat.slice(-3).map((item, index) => <div className={`chat-message ${item.role}`} key={`${item.role}-${index}`}><div className="chat-avatar">{item.role === 'assistant' ? <Sparkles size={13}/> : 'JM'}</div><div><div className="chat-bubble">{item.text}</div>{item.citations?.length ? <div className="citation-list">{item.citations.map((citation) => <span className="citation-chip" key={citation}><FileCheck2 size={11}/>{citation}</span>)}</div> : null}</div></div>)}{chatLoading && <div className="chat-message assistant"><div className="chat-avatar"><Sparkles size={13}/></div><div className="chat-bubble typing"><i/><i/><i/></div></div>}<div ref={chatEndRef}/></div><form className="copilot-input" onSubmit={submitMessage}><Command size={15}/><input value={message} onChange={(event) => setMessage(event.target.value)} placeholder="Ask about capacity, staffing, or operational policies…" aria-label="Ask HealthIntel Copilot"/><span className="input-shortcut">↵</span><button type="submit" aria-label="Send message" disabled={!message.trim() || chatLoading}><Send size={16}/></button></form><div className="copilot-foot"><span><i className="foot-check"><Check size={9}/></i> Responses include evidence when available</span><span>AI can make mistakes · Verify before taking action</span></div></section>

          <footer className="page-footer"><span>HealthIntel AI <b>·</b> Operational decision support</span><span><span className="footer-dot"/> {apiState === 'connected' ? 'API connected' : apiState === 'loading' ? 'Connecting to API' : 'Synthetic demo data'} <b>·</b> No clinical decisions</span></footer>
          </div>}

          {activeNav === 'Capacity planning' && <section className="workspace-view view-stack">
            <div className="view-callout"><BedDouble size={17}/><div><strong>Capacity scenario · synthetic operational data</strong><span>Projection inputs and assumptions are illustrative. This view does not make bed or staffing changes.</span></div><button className="primary-button" onClick={() => setScenarioOpen(true)}><Plus size={15}/> Adjust scenario</button></div>
            <div className="kpi-grid view-kpis"><article className="kpi-card"><div className="kpi-top"><span>Current occupied beds</span><span className="kpi-icon blue-icon"><BedDouble size={16}/></span></div><div className="kpi-value">{formatNumber(occupied)}</div><div className="kpi-foot">Synthetic baseline</div></article><article className="kpi-card"><div className="kpi-top"><span>Projected occupied beds</span><span className="kpi-icon violet-icon"><Activity size={16}/></span></div><div className="kpi-value">{formatNumber(projectedDemand)}</div><div className="kpi-foot">7-day scenario estimate</div></article><article className="kpi-card"><div className="kpi-top"><span>Staffed capacity</span><span className="kpi-icon amber-icon"><Users size={16}/></span></div><div className="kpi-value">{formatNumber(effectiveCapacity)}</div><div className="kpi-foot">Beds in current scenario</div></article><article className="kpi-card"><div className="kpi-top"><span>Estimated gap</span><span className="kpi-icon amber-icon"><Zap size={16}/></span></div><div className="kpi-value">{formatNumber(shortage)}<small className="unit-label">beds</small></div><div className="kpi-foot">{utilization}% demand to capacity</div></article></div>
            <article className="panel view-panel"><div className="panel-header"><div><div className="section-kicker">SEVEN-DAY OUTLOOK</div><h2>Daily demand and scenario staffed capacity</h2></div><span className="synthetic-pill"><Sparkles size={12}/> Synthetic forecast</span></div><div className="table-wrap"><table className="data-table"><thead><tr><th>Day</th><th>Projected occupied beds</th><th>Staffed capacity</th><th>Utilization</th><th>Planning signal</th><th>Projection basis</th></tr></thead><tbody>{forecast.map((point, index) => { const isScenarioRow = index === forecast.length - 1 && scenarioDirty; const displayedCapacity = isScenarioRow ? effectiveCapacity : point.capacity; const load = Math.round(point.demand / Math.max(1, displayedCapacity) * 100); return <tr key={`${point.day}-${index}`}><td>{point.day}</td><td>{formatNumber(point.demand)}</td><td>{formatNumber(displayedCapacity)}</td><td>{load}%</td><td><span className={`signal-tag ${load >= 95 ? 'high' : load >= 90 ? 'watch' : 'normal'}`}>{load >= 95 ? 'Near staffed capacity' : load >= 90 ? 'Elevated pressure' : 'Within modeled range'}</span></td><td>{isScenarioRow ? 'Scenario input applied' : 'Baseline forecast'}</td></tr>})}</tbody></table></div><p className="view-footnote">Forecast method: illustrative synthetic scenario baseline. Validate assumptions with authorized operations teams before acting.</p></article>
          </section>}

          {activeNav === 'Workforce' && <section className="workspace-view view-stack">
            <div className="illustrative-notice"><Users size={18}/><div><strong>Illustrative workforce planner · no workforce feed connected</strong><span>These editable sample inputs are assumptions for demonstration, not reported staffing data or a schedule recommendation.</span></div></div>
            <div className="kpi-grid view-kpis workforce-kpis"><article className="kpi-card"><div className="kpi-top"><span>Coverage from inputs</span><span className="kpi-icon violet-icon"><Users size={16}/></span></div><div className="kpi-value">{workforceCoverage === null ? 'N/A' : <>{Math.min(100, workforceCoverage)}<small>%</small></>}</div><div className="kpi-foot">{requiredAssignments === 0 ? 'No assignments required' : 'available assignments ÷ required assignments'}</div></article><article className="kpi-card"><div className="kpi-top"><span>Unfilled assignments</span><span className="kpi-icon amber-icon"><Clock3 size={16}/></span></div><div className="kpi-value">{formatNumber(workforceGap)}<small className="unit-label">shifts</small></div><div className="kpi-foot">max(0, required − available)</div></article><article className="kpi-card"><div className="kpi-top"><span>Extra assignments</span><span className="kpi-icon teal-icon"><CheckCircle2 size={16}/></span></div><div className="kpi-value">{formatNumber(Math.max(0, availableAssignments - requiredAssignments))}<small className="unit-label">shifts</small></div><div className="kpi-foot">available beyond modeled need</div></article></div>
            <article className="panel view-panel workforce-input-panel"><div className="panel-header"><div><div className="section-kicker">TRANSPARENT INPUTS</div><h2>Shift assignment scenario</h2></div><button className="secondary-button" onClick={() => { setRequiredAssignments(50); setAvailableAssignments(46) }}>Reset assumptions</button></div><div className="assumption-grid"><label><span>Required assignments · next 7 days</span><input type="number" min="0" max="5000" value={requiredAssignments} onChange={(event) => setRequiredAssignments(Math.max(0, Number(event.target.value)))}/><small>Illustrative sample demand input</small></label><label><span>Available assignments · next 7 days</span><input type="number" min="0" max="5000" value={availableAssignments} onChange={(event) => setAvailableAssignments(Math.max(0, Number(event.target.value)))}/><small>Illustrative sample supply input</small></label></div><div className="formula-note"><strong>Calculation</strong><code>coverage = N/A when required = 0; otherwise min(100%, available ÷ required); gap = max(0, required − available)</code><span>No staff are allocated, contacted, or scheduled by this tool.</span></div></article>
          </section>}

          {activeNav === 'Knowledge' && <section className="workspace-view view-stack">
            <div className="illustrative-notice"><FileText size={18}/><div><strong>Fictional sample policy library</strong><span>Bundled demonstration text only. It is not an actual hospital policy and must not guide real operational or clinical decisions.</span></div><span className={`data-mode ${policyState === 'connected' ? 'live' : ''}`}>{policyState === 'connected' ? 'API connected' : policyState === 'loading' ? 'Loading' : policyState === 'offline' ? 'API offline' : 'Ready'}</span></div>
            <article className="panel view-panel knowledge-search-panel"><div className="section-kicker">CITED POLICY RETRIEVAL</div><h2>Search sample operations guidance</h2><p className="view-footnote">Search uses the local demo Copilot endpoint and returns the matched fictional policy IDs with excerpt evidence.</p><form className="knowledge-search" onSubmit={searchPolicies}><input value={policyQuery} onChange={(event) => setPolicyQuery(event.target.value)} placeholder="Try: capacity escalation or human approval" aria-label="Search sample policies"/><button className="primary-button" type="submit" disabled={!policyQuery.trim() || policySearchLoading || apiState !== 'connected'}><FileText size={15}/>{policySearchLoading ? 'Searching…' : 'Search policies'}</button></form>{policyState === 'offline' && <div className="inline-status error">Policy library is unavailable. Start the local API, then retry. No policy content is fabricated by this page.<button className="text-button" onClick={() => setPolicyRetryCount((count) => count + 1)}>Retry</button></div>}{policySearchError && <div className="inline-status error">{policySearchError}</div>}{policyAnswer && <div className="retrieval-answer"><strong>Advisory response</strong><p>{policyAnswer}</p></div>}{policyHits.length > 0 && <div className="retrieval-results"><h3>Retrieved citations</h3>{policyHits.map((hit, index) => <article className="retrieval-hit" key={`${hit.citation}-${index}`}><span className="citation-chip"><FileCheck2 size={12}/>{hit.citation}</span><p>{hit.excerpt}</p></article>)}</div>}</article>
            <article className="panel view-panel"><div className="panel-header"><div><div className="section-kicker">BUNDLED EXAMPLES</div><h2>Sample policy sections</h2></div><span className="synthetic-pill">Fictional demonstration text</span></div>{policyState === 'loading' ? <div className="empty-view">Loading the bundled sample policy library…</div> : policyState === 'connected' && policies.length ? <div className="policy-grid">{policies.map((policy) => <article className="policy-card" key={policy.section_id}><span className="citation-chip"><FileCheck2 size={12}/>{policy.citation}</span><h3>{policy.title}</h3><p>{policy.body}</p><div>{policy.tags?.map((tag) => <span className="policy-tag" key={tag}>{tag}</span>)}</div><small>{policy.source ?? 'Bundled fictional sample policy'}</small></article>)}</div> : policyState === 'offline' ? <div className="empty-view">The fictional policy content is not loaded while the API is offline. Retry the local API to view its bundled sections.</div> : <div className="empty-view">Waiting to load sample sections.</div>}</article>
          </section>}

          {activeNav === 'Agent activity' && <section className="workspace-view view-stack">
            <div className="illustrative-notice"><Activity size={18}/><div><strong>Workflow trace · deterministic software steps</strong><span>These are software workflow steps over synthetic data, not autonomous clinical agents. No operational actions are executed.</span></div></div>
            <article className="panel view-panel"><div className="panel-header"><div><div className="section-kicker">LATEST WORKFLOW</div><h2>{overview.workflowId ? `Workflow ${overview.workflowId.slice(0, 8)}` : 'No Copilot workflow yet'}</h2></div><span className="synthetic-pill">{agents.length} steps</span></div>{overview.workflowNotice && <p className="view-footnote">{overview.workflowNotice}</p>}{agents.length ? <div className="trace-detail-list">{agents.map((agent, index) => <article className="trace-detail-row" key={`${agent.name}-${index}`}><span className={`agent-state ${agent.state}`}>{agent.state === 'complete' ? <Check size={13}/> : agent.state === 'running' ? <span className="spin-dot"/> : <Clock3 size={13}/>}</span><div><h3>{index + 1}. {agent.name}</h3><p>{agent.detail}</p></div><span className={`agent-status ${agent.state}`}>{agent.state === 'complete' ? 'Completed' : agent.state === 'running' ? 'Working' : agent.state === 'skipped' ? 'Skipped' : agent.state === 'idle' ? 'Idle' : 'Queued'}</span></article>)}</div> : <div className="empty-view">Ask the Copilot on the Command center to create a workflow trace from a synthetic-data request.</div>}</article>
          </section>}

          {activeNav === 'Approvals' && <section className="workspace-view view-stack">
            <div className="illustrative-notice"><ShieldCheck size={18}/><div><strong>Sample approval records · local demo only</strong><span>These seeded records are not generated from the latest Copilot analysis. Approve or decline records a local review decision only; no operational change is executed.</span></div></div>
            <article className="panel view-panel"><div className="panel-header"><div><div className="section-kicker">SAMPLE APPROVAL RECORDS</div><h2>Seeded records awaiting review</h2><p className="view-footnote">Not linked to the latest recommendation or a real hospital request.</p></div><span className="approval-badge">{pendingApprovals.length}</span></div>{pendingApprovals.length ? <div className="approval-view-list">{pendingApprovals.map((approval) => <article className="approval-view-card" key={approval.id}><div><span className="approval-id">{approval.id}</span><h3>{approval.title}</h3><p>{approval.note}</p><small>Last updated · {approval.submitted}</small></div><div className="approval-actions"><button className="approve-button" disabled={apiState !== 'connected'} onClick={() => void decide(approval, 'approve')}><Check size={13}/> Record approve</button><button className="reject-button" disabled={apiState !== 'connected'} onClick={() => void decide(approval, 'reject')}>Record decline</button></div></article>)}</div> : <div className="empty-view">No pending sample records returned by the local API. This demo does not create approval records from Copilot recommendations.</div>}</article>
            <article className="panel view-panel"><div className="panel-header"><div><div className="section-kicker">AUDIT HISTORY</div><h2>Recorded decisions</h2></div></div>{auditLog.length ? <div className="table-wrap"><table className="data-table"><thead><tr><th>Approval</th><th>Event</th><th>Reviewer</th><th>Recorded at</th></tr></thead><tbody>{auditLog.map((item, index) => <tr key={`${item.approval_id}-${item.event}-${index}`}><td>{item.approval_id}</td><td>{item.event}</td><td>{item.reviewer ?? '—'}</td><td>{item.occurred_at}</td></tr>)}</tbody></table></div> : <div className="empty-view">No audit events returned yet. Decisions are available only when the API is connected.</div>}</article>
          </section>}
        </div>
      </main>

      {scenarioOpen && <div className="modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget && !scenarioSaving) setScenarioOpen(false) }}><section className="scenario-modal" role="dialog" aria-modal="true" aria-labelledby="scenario-title"><div className="modal-heading"><div><div className="section-kicker">WHAT-IF PLANNER</div><h2 id="scenario-title">Adjust capacity scenario</h2></div><button className="icon-button" onClick={() => setScenarioOpen(false)} aria-label="Close scenario" disabled={scenarioSaving}><X size={18}/></button></div><p className="modal-intro">Adjust the synthetic assumptions; estimates recalculate as you move each slider. The API can calculate the scenario, but it does not save named scenarios or change hospital systems.</p><label className="slider-field"><span><span>Admissions · next 7 days</span><strong>{admissions}</strong></span><input type="range" min="60" max="200" step="5" value={admissions} onChange={(event) => { setAdmissions(Number(event.target.value)); setScenarioDirty(true); setScenarioResult(null); setScenarioError('') }}/><small>Synthetic estimate only</small></label><label className="slider-field"><span><span>Discharges · next 7 days</span><strong>{discharges}</strong></span><input type="range" min="30" max="140" step="5" value={discharges} onChange={(event) => { setDischarges(Number(event.target.value)); setScenarioDirty(true); setScenarioResult(null); setScenarioError('') }}/><small>Synthetic estimate only</small></label><label className="slider-field"><span><span>Additional staffed beds</span><strong>{staffedBeds}</strong></span><input type="range" min="0" max="60" step="2" value={staffedBeds} onChange={(event) => { setStaffedBeds(Number(event.target.value)); setScenarioDirty(true); setScenarioResult(null); setScenarioError('') }}/><small>Requires staffing and operations review</small></label><div className="scenario-result"><div><span>Projected demand</span><strong>{formatNumber(projectedDemand)} beds</strong></div><div><span>Staffed capacity</span><strong>{formatNumber(effectiveCapacity)} beds</strong></div><div className={shortage > 0 ? 'result-alert' : 'result-ok'}><span>Estimated gap</span><strong>{shortage > 0 ? `${shortage} beds` : 'No gap'}</strong></div></div>{scenarioError && <div className="scenario-error" role="alert">{scenarioError}</div>}<div className="modal-safety"><ShieldCheck size={15}/> Advisory planning estimate only · No staffing or bed changes are made.</div><div className="modal-actions scenario-actions"><button className="secondary-button" disabled={scenarioSaving} onClick={() => { setAdmissions(120); setDischarges(65); setStaffedBeds(0); setScenarioResult(null); setScenarioDirty(false); setScenarioError('') }}>Reset</button><button className="secondary-button" disabled={scenarioSaving} onClick={applyLocalScenario}>Apply local estimate</button><button className="primary-button" disabled={scenarioSaving || apiState !== 'connected'} onClick={() => void runScenario()}>{scenarioSaving ? 'Calculating…' : apiState === 'connected' ? 'Run API calculation' : 'API unavailable'} <ArrowRight size={15}/></button></div></section></div>}
    </div>
  )
}
