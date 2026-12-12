export const fixture = 'econ-dev-04'
export const policies = { candidate: 'Candidate', road: 'Road-first', myopic: 'Immediate cost' }
export type Policy = keyof typeof policies
export type Rates = { km: number; hour: number; churn: number }
export type Inputs = Rates & {
  fixture: typeof fixture
  percent: number
  policy: Policy
  against: Policy | 'recorded'
}
export const defaults: Inputs = {
  fixture,
  km: 65,
  hour: 3600,
  churn: 275,
  percent: 100,
  policy: 'candidate',
  against: 'recorded',
}
export const bounds = { km: [0, 500], hour: [0, 15000], churn: [0, 5000], percent: [10, 300] } as const
export function inputs(value: unknown): Inputs {
  const s = value as Inputs
  if (
    !s ||
    s.fixture !== fixture ||
    Object.keys(s).length !== Object.keys(defaults).length ||
    typeof s.policy !== 'string' ||
    !Object.hasOwn(policies, s.policy) ||
    typeof s.against !== 'string' ||
    !(s.against === 'recorded' || Object.hasOwn(policies, s.against))
  )
    throw Error('Unknown fixture or policy.')
  for (const key of Object.keys(bounds) as (keyof typeof bounds)[]) {
    const [min, max] = bounds[key]
    if (!Number.isInteger(s[key]) || s[key] < min || s[key] > max) throw Error(`Invalid ${key} rate.`)
  }
  return s
}
export type Page = 'recorded' | 'reprice' | 'rerun'
export type ScenarioLink = { page: Page; time: number; pending: boolean; settings: Inputs }
export const times = [0, 12, 35, 56, 75, 98, 120, 141, 159, 180, 300]
export function econHash({ page, time, pending, settings: s }: ScenarioLink) {
  return `#econ.v1.${fixture}.${page}.${time}.${pending ? 'pending' : 'shown'}.${s.policy}.${s.against}.${s.percent}.${s.km}.${s.hour}.${s.churn}`
}
export function readEconHash(hash: string): ScenarioLink {
  if (!hash || hash === '#econ')
    return { page: 'recorded', time: 159, pending: false, settings: defaults }
  const [name, version, day, page, minute, state, policy, against, percent, km, hour, churn] =
    hash.split('.')
  if (
    hash.length > 128 ||
    hash.split('.').length !== 12 ||
    name !== '#econ' ||
    version !== 'v1' ||
    !['recorded', 'reprice', 'rerun'].includes(page) ||
    !['pending', 'shown'].includes(state) ||
    ![minute, percent, km, hour, churn].every((n) => /^\d+$/.test(n)) ||
    !times.includes(+minute) ||
    ([0, 300].includes(+minute) && state === 'pending')
  )
    throw Error('Invalid economics link.')
  const settings = inputs({
    fixture: day,
    policy,
    against,
    percent: +percent,
    km: +km,
    hour: +hour,
    churn: +churn,
  })
  if (
    (page !== 'rerun' &&
      (settings.percent !== 100 || policy !== 'candidate' || against !== 'recorded')) ||
    (page === 'recorded' &&
      (settings.km !== defaults.km ||
        settings.hour !== defaults.hour ||
        settings.churn !== defaults.churn))
  )
    throw Error('Settings do not match this mode.')
  return { page: page as Page, time: +minute, pending: state === 'pending', settings }
}
