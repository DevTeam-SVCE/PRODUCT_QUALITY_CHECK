import React, { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { AlertCircle, CheckCircle2, Eye, EyeOff } from 'lucide-react';
import { useAppTranslation } from '../../i18n/LanguageContext';
import { ApiError, describeApiError, login, register } from '../../api/pqcApi';

/** The backend's answer, phrased for the login form. */
export function describeAuthError(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.errorCode === 'INVALID_CREDENTIALS') return 'E-mail address or password is incorrect.';
    if (err.errorCode === 'REGISTRATION_CLOSED') return 'Registration is closed: ask an administrator to create your account.';
    if (err.errorCode === 'EMAIL_ALREADY_REGISTERED') return 'An account with this e-mail address already exists: sign in instead.';
    if (err.errorCode === 'TOO_MANY_LOGIN_ATTEMPTS') return err.message;
  }
  return describeApiError(err);
}

type AuthMode = 'login' | 'signup' | 'forgot';

export const AuthPages: React.FC<{ initialMode: AuthMode }> = ({
  initialMode,
}) => {
  const { t } = useAppTranslation();
  const navigate = useNavigate();
  const [mode, setMode] = useState<AuthMode>(initialMode);
  const [email, setEmail] = useState('');
  const [companyName, setCompanyName] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [termsAccepted, setTermsAccepted] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  useEffect(() => {
    setMode(initialMode);
    setError(null);
    setSuccess(null);
  }, [initialMode]);

  const [busy, setBusy] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccess(null);

    const emailValid = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim());
    if (!emailValid) {
      setError(t.auth.validationEmail);
      return;
    }

    if (mode === 'signup' && companyName.trim().length < 2) {
      setError(t.auth.validationCompany);
      return;
    }

    if (mode !== 'forgot' && password.length < 8) {
      setError(t.auth.validationPasswordLength);
      return;
    }

    if (mode === 'signup' && password !== confirmPassword) {
      setError(t.auth.validationPasswordMismatch);
      return;
    }

    if (mode === 'signup' && !termsAccepted) {
      setError(t.auth.validationTerms);
      return;
    }

    if (mode === 'forgot') {
      // no e-mail service exists: say so instead of pretending a reset message was sent
      setSuccess(t.auth.resetSuccess);
      return;
    }

    setBusy(true);
    try {
      if (mode === 'login') await login(email.trim(), password);
      else await register(email.trim(), password, companyName.trim());
      setSuccess(mode === 'login' ? t.auth.loginSuccess : t.auth.signupSuccess);
      navigate('/app');
    } catch (err) {
      setError(describeAuthError(err));
    } finally {
      setBusy(false);
    }
  };

  const title =
    mode === 'login'
      ? t.auth.loginTitle
      : mode === 'signup'
        ? t.auth.signupTitle
        : t.auth.forgotTitle;
  const subtitle =
    mode === 'login'
      ? t.auth.loginSubtitle
      : mode === 'signup'
        ? t.auth.signupSubtitle
        : t.auth.forgotSubtitle;

  return (
    <div className="min-h-screen bg-[#F2F5F7] flex flex-col justify-center px-4 py-12">
      <div className="mx-auto w-full max-w-md">
        <div className="mb-6 text-center">
          <Link
            to="/"
            className="font-display text-lg font-bold tracking-tight text-[#17232D]"
          >
            {t.brandName}
          </Link>
        </div>

        <div className="rounded-xl border border-[#DCE3E8] bg-[#FFFFFF] p-6 sm:p-8">
          <h1 className="font-display text-xl font-bold text-[#17232D]">
            {title}
          </h1>
          <p className="mt-1 text-sm text-[#647586]">{subtitle}</p>

          <p className="mt-4 rounded-md border border-[#DCE3E8] bg-[#E9EFF2] px-3 py-2 text-xs text-[#455563]">
            {t.auth.frontendOnlyNote}
          </p>

          {error && (
            <div
              role="alert"
              className="mt-4 flex items-start gap-2 rounded-md border border-[#DC5454]/40 bg-[#DC5454]/8 px-3 py-2.5 text-xs text-[#DC5454]"
            >
              <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" aria-hidden="true" />
              <span>{error}</span>
            </div>
          )}

          {success && (
            <div
              role="status"
              className="mt-4 flex items-start gap-2 rounded-md border border-[#16A36A]/40 bg-[#16A36A]/8 px-3 py-2.5 text-xs text-[#16A36A]"
            >
              <CheckCircle2 className="h-4 w-4 shrink-0 mt-0.5" aria-hidden="true" />
              <span>{success}</span>
            </div>
          )}

          <form onSubmit={handleSubmit} className="mt-5 space-y-4" noValidate>
            <div>
              <label
                htmlFor="auth-email"
                className="block text-xs font-medium text-[#17232D]"
              >
                {t.auth.emailLabel}
              </label>
              <input
                id="auth-email"
                type="email"
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="operator@manufacturing.example"
                className="mt-1.5 w-full rounded-md border border-[#DCE3E8] bg-[#F2F5F7] px-3 py-2 text-sm text-[#17232D] focus:border-[#087E8B] focus:bg-[#FFFFFF] focus:outline-none"
              />
            </div>

            {mode === 'signup' && (
              <div>
                <label
                  htmlFor="auth-company"
                  className="block text-xs font-medium text-[#17232D]"
                >
                  {t.auth.companyLabel}
                </label>
                <input
                  id="auth-company"
                  type="text"
                  autoComplete="organization"
                  value={companyName}
                  onChange={(e) => setCompanyName(e.target.value)}
                  placeholder={t.auth.companyPlaceholder}
                  className="mt-1.5 w-full rounded-md border border-[#DCE3E8] bg-[#F2F5F7] px-3 py-2 text-sm text-[#17232D] focus:border-[#087E8B] focus:bg-[#FFFFFF] focus:outline-none"
                />
              </div>
            )}

            {mode !== 'forgot' && (
              <div>
                <label
                  htmlFor="auth-password"
                  className="block text-xs font-medium text-[#17232D]"
                >
                  {t.auth.passwordLabel}
                </label>
                <div className="relative mt-1.5">
                  <input
                    id="auth-password"
                    type={showPassword ? 'text' : 'password'}
                    autoComplete={
                      mode === 'login' ? 'current-password' : 'new-password'
                    }
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    className="w-full rounded-md border border-[#DCE3E8] bg-[#F2F5F7] px-3 py-2 pr-10 text-sm text-[#17232D] focus:border-[#087E8B] focus:bg-[#FFFFFF] focus:outline-none"
                  />
                  <button
                    type="button"
                    aria-label={
                      showPassword ? t.auth.hidePassword : t.auth.showPassword
                    }
                    onClick={() => setShowPassword((v) => !v)}
                    className="absolute inset-y-0 right-0 flex items-center px-3 text-[#647586] hover:text-[#17232D]"
                  >
                    {showPassword ? (
                      <EyeOff className="h-4 w-4" aria-hidden="true" />
                    ) : (
                      <Eye className="h-4 w-4" aria-hidden="true" />
                    )}
                  </button>
                </div>
              </div>
            )}

            {mode === 'signup' && (
              <div>
                <label
                  htmlFor="auth-confirm"
                  className="block text-xs font-medium text-[#17232D]"
                >
                  {t.auth.confirmPasswordLabel}
                </label>
                <input
                  id="auth-confirm"
                  type={showPassword ? 'text' : 'password'}
                  autoComplete="new-password"
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  className="mt-1.5 w-full rounded-md border border-[#DCE3E8] bg-[#F2F5F7] px-3 py-2 text-sm text-[#17232D] focus:border-[#087E8B] focus:bg-[#FFFFFF] focus:outline-none"
                />
              </div>
            )}

            {mode === 'signup' && (
              <label
                htmlFor="auth-terms"
                className="flex items-start gap-2.5 text-xs leading-relaxed text-[#455563] cursor-pointer"
              >
                <input
                  id="auth-terms"
                  type="checkbox"
                  checked={termsAccepted}
                  onChange={(e) => setTermsAccepted(e.target.checked)}
                  className="mt-0.5 h-4 w-4 shrink-0 rounded border-[#DCE3E8] accent-[#087E8B]"
                />
                <span>{t.auth.termsLabel}</span>
              </label>
            )}

            <button
              type="submit"
              disabled={busy}
              className="w-full rounded-md bg-[#087E8B] px-4 py-2.5 text-sm font-semibold text-white hover:bg-[#066875] transition-colors"
            >
              {mode === 'login'
                ? t.auth.signInBtn
                : mode === 'signup'
                  ? t.auth.createAccountBtn
                  : t.auth.sendResetBtn}
            </button>
          </form>

          <div className="mt-5 flex flex-wrap items-center justify-between gap-2 border-t border-[#DCE3E8] pt-4 text-xs">
            {mode === 'login' && (
              <>
                <button
                  type="button"
                  onClick={() => {
                    setError(null);
                    setSuccess(null);
                    setMode('forgot');
                  }}
                  className="text-[#087E8B] hover:underline"
                >
                  {t.auth.forgotLink}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setError(null);
                    setSuccess(null);
                    setMode('signup');
                  }}
                  className="text-[#455563] hover:text-[#17232D] hover:underline"
                >
                  {t.auth.noAccountLink}
                </button>
              </>
            )}

            {mode === 'signup' && (
              <button
                type="button"
                onClick={() => {
                  setError(null);
                  setSuccess(null);
                  setMode('login');
                }}
                className="text-[#087E8B] hover:underline"
              >
                {t.auth.haveAccountLink}
              </button>
            )}

            {mode === 'forgot' && (
              <button
                type="button"
                onClick={() => {
                  setError(null);
                  setSuccess(null);
                  setMode('login');
                }}
                className="text-[#087E8B] hover:underline"
              >
                {t.auth.backToLogin}
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
