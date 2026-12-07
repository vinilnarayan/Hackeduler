import { useEffect, useState } from 'react'
import { KeyRound } from 'lucide-react'
import { APP_VERSION_LABEL, CONTACT_EMAIL, CREDIT, Logo } from '../components/Brand'
import { get, validationMessage } from '../api/client'
import { useAuth } from '../lib/auth'
import { useTheme } from '../lib/theme'
import { ThemeControls } from '../components/ThemeMenu'

interface PublicSSO {
  providers: { slug: string; display_name: string; provider_type: string }[]
  local_login_mode: 'all' | 'admins_only' | 'disabled'
  auto_redirect: boolean
}

export const SSO_ERRORS: Record<string, string> = {
  provider_unavailable: 'The sign-in provider is unavailable or not enabled. Try again or contact the OffSec team.',
  session_expired: 'Your sign-in session expired. Please try again.',
  state_mismatch: 'The sign-in request could not be verified. Please try again.',
  idp_error: 'Sign-in was cancelled or refused by the identity provider.',
  token_exchange_failed: 'The identity provider did not complete the sign-in. Please contact an administrator.',
  invalid_token: 'The identity provider returned an invalid sign-in token.',
  email_missing: 'Your identity provider did not supply a verified email address.',
  domain_not_allowed: 'Your email domain is not permitted to use this application.',
  group_not_allowed: 'You are not a member of a group that is permitted to use this application.',
  not_provisioned: 'No account exists for you yet. Ask an OffSec administrator to grant access.',
  account_disabled: 'Your account has been disabled.',
  identity_conflict: 'Your email address is already linked to a different sign-in identity. Contact an administrator.',
  rate_limited: 'Too many sign-in attempts. Please wait a minute and try again.',
  internal_error: 'Sign-in could not be completed because of a server problem. Please contact an administrator; the details are in Admin > Single Sign-On > Sign-ins.',
  login_failed: 'Sign-in failed. Please try again.',
}

const ICON: Record<string, string> = { entra: '▦', okta: '◎', google: 'G', keycloak: '⚿', generic: '⇥' }

export default function Login() {
  const { login } = useAuth()
  const { style } = useTheme()
  const params = new URLSearchParams(window.location.search)
  const ssoError = params.get('sso_error')
  const [forceLocal, setForceLocal] = useState(params.get('local') === '1')
  const [cfg, setCfg] = useState<PublicSSO | null>(null)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(ssoError ? SSO_ERRORS[ssoError] ?? 'Sign-in failed.' : null)
  const [busy, setBusy] = useState(false)
  const [showLocal, setShowLocal] = useState(false)

  useEffect(() => {
    get<PublicSSO>('/api/auth/sso/providers')
      .then((c) => {
        setCfg(c)
        if (c.auto_redirect && !ssoError && !forceLocal) window.location.assign(`/api/auth/sso/${c.providers[0].slug}/login`)
      })
      .catch(() => setCfg({ providers: [], local_login_mode: 'all', auto_redirect: false }))
  }, [])

  const providers = cfg?.providers ?? []
  const mode = cfg?.local_login_mode ?? 'all'
  // The password form is the backup: hidden behind a small link when SSO is available; shown straight away when there is no SSO provider.
  const localVisible = forceLocal || showLocal || (providers.length === 0 && mode !== 'disabled')
  const passwordOnly = providers.length > 0 && localVisible   // SSO button hidden while the backup form is open
  const backToSso = () => { setShowLocal(false); setForceLocal(false); setError(null); window.history.replaceState({}, '', '/login') }

  const form = (
    <div className="space-y-4">
        <div className="flex items-center gap-2">
          <Logo className="h-12 w-12" />
          <div><h1 className="text-lg font-semibold">Hackeduler</h1><p className="text-xs text-slate-500">{passwordOnly ? 'Sign in with email & password' : 'Sign in to continue'}</p></div>
        </div>
        {error && <div className="rounded border border-red-200 bg-red-50 p-2 text-sm text-red-800" role="alert">{error}</div>}

        {providers.length > 0 && !passwordOnly && (
          <div className="space-y-2">
            {providers.map((p) => (
              <a key={p.slug} href={`/api/auth/sso/${encodeURIComponent(p.slug)}/login`} className="btn-primary w-full py-3 text-base shadow-md">
                <span aria-hidden className="font-bold">{ICON[p.provider_type] ?? '⇥'}</span>{p.display_name}
              </a>
            ))}
          </div>
        )}

        {localVisible ? (
          <form className="space-y-3" onSubmit={async (e) => {
            e.preventDefault(); setBusy(true); setError(null)
            try { await login(email, password); window.history.replaceState({}, '', '/') } catch (err) { setError(validationMessage(err)) } finally { setBusy(false) }
          }}>
            {mode === 'admins_only' && <p className="text-xs text-amber-700">Password sign-in is limited to administrators (break-glass access).</p>}
            <div><label className="label" htmlFor="email">Email</label><input id="email" className="input" type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} /></div>
            <div><label className="label" htmlFor="password">Password</label><input id="password" className="input" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} /></div>
            <button className="btn-primary w-full" disabled={busy}>{busy ? 'Signing in…' : 'Sign in with password'}</button>
          </form>
        ) : null}

        {passwordOnly && (
          <button type="button" className="btn-secondary w-full" onClick={backToSso}>← Back to {providers.length === 1 ? (/^sign in/i.test(providers[0].display_name) ? providers[0].display_name : `Sign in with ${providers[0].display_name}`) : 'single sign-on'}</button>
        )}
        {!localVisible && providers.length > 0 && mode !== 'disabled' && (
          <button type="button" className="btn-ghost w-full text-xs text-slate-500 underline" onClick={() => setShowLocal(true)}>
            <KeyRound className="h-3.5 w-3.5" />{mode === 'admins_only' ? 'Administrator password sign-in' : 'Trouble signing in? Use email & password'}
          </button>
        )}
        {cfg && mode === 'disabled' && !forceLocal && providers.length === 0 && (
          <p className="text-sm text-slate-600">No sign-in method is currently available. Contact the OffSec team.</p>
        )}
        <p className="text-center text-[11px] text-slate-400">Internal use only. All activity is audited.</p>
        <p className="text-center text-[11px] text-slate-400">Hackeduler {APP_VERSION_LABEL}</p>
        <p className="text-center text-[11px] text-slate-500">Designed and developed by {CREDIT}<br /><a className="underline" href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a></p>
      <div className="border-t border-slate-200 pt-3"><ThemeControls compact /></div>
    </div>
  )

  // Style A: a branded panel beside the form. Style B: one centred card on a softly lit background.
  if (style === 'B') {
    return (
      <div className="flex min-h-screen items-center justify-center bg-page p-4" style={{ backgroundImage: 'radial-gradient(900px 420px at 85% -10%, color-mix(in srgb, var(--ac-solid) 24%, transparent), transparent)' }}>
        <div className="card w-full max-w-sm p-6">{form}</div>
      </div>
    )
  }
  return (
    <div className="flex min-h-screen bg-surface">
      <div className="relative hidden flex-1 flex-col justify-end overflow-hidden p-12 text-white lg:flex" style={{ background: 'linear-gradient(145deg,#312e81 0%,#4f46e5 55%,#7c3aed 100%)' }}>
        <div aria-hidden className="absolute -top-28 -right-28 h-96 w-96 rounded-full bg-white/10" />
        <div aria-hidden className="absolute -bottom-32 -left-24 h-[26rem] w-[26rem] rounded-full bg-white/10" />
        <div className="relative max-w-md">
          <div className="text-4xl leading-tight font-bold tracking-tight">Book security testing in minutes, not email threads.</div>
          <p className="mt-4 text-base text-white/85">One place for requesters, engineers and admins to plan assessments, share reports and keep capacity honest.</p>
        </div>
      </div>
      <div className="flex flex-1 items-center justify-center p-6"><div className="w-full max-w-sm">{form}</div></div>
    </div>
  )
}
