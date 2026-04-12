/**
 * Vue I18n configuration.
 *
 * Sets up internationalisation with English as the default locale and
 * Chinese (Simplified) as the alternative.  The active locale is persisted
 * to ``localStorage`` so the user's preference survives page reloads.
 */

import { createI18n } from 'vue-i18n'
import en from './locales/en.json'
import zh from './locales/zh.json'

/** localStorage key used to persist the user's locale preference. */
export const LOCALE_STORAGE_KEY = 'app-locale'

/** Supported locale identifiers. */
export const SUPPORTED_LOCALES = {
  EN: 'en',
  ZH: 'zh',
} as const

export type SupportedLocale = (typeof SUPPORTED_LOCALES)[keyof typeof SUPPORTED_LOCALES]

/** Ordered list for UI iteration. */
export const SUPPORTED_LOCALE_LIST: SupportedLocale[] = [SUPPORTED_LOCALES.EN, SUPPORTED_LOCALES.ZH]

/** Descriptive entry for the language selector UI. */
export interface LocaleEntry {
  code: SupportedLocale
  label: string
}

/** Locale entries with human-readable labels for the selector dropdown. */
export const LOCALE_ENTRIES: LocaleEntry[] = [
  { code: SUPPORTED_LOCALES.EN, label: 'English' },
  { code: SUPPORTED_LOCALES.ZH, label: '\u4e2d\u6587\uff08\u7b80\u4f53\uff09' },
]

/** Resolve the initial locale from localStorage (fallback: English). */
function getPersistedLocale(): SupportedLocale {
  const stored = localStorage.getItem(LOCALE_STORAGE_KEY)
  if (stored === SUPPORTED_LOCALES.ZH) return SUPPORTED_LOCALES.ZH
  return SUPPORTED_LOCALES.EN
}

const i18n = createI18n({
  legacy: false,
  locale: getPersistedLocale(),
  fallbackLocale: SUPPORTED_LOCALES.EN,
  messages: { en, zh },
})

export default i18n
