/**
 * Pinia store for the email feature.
 *
 * Manages email list, detail view, sync state, and compose mode.
 */

import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import {
  syncEmails,
  listEmails,
  getEmailDetail,
  updateEmailFlag,
  sendEmail,
  getEmailSettings,
  updateEmailSettings as apiUpdateEmailSettings,
  testEmailConnection,
  clearEmailCache,
  type EmailSummary,
  type EmailDetail,
  type EmailSyncResult,
  type SendEmailRequest,
  type EmailSettingsInfo,
  type EmailConnectionTestResult,
  type ClearCacheResult,
} from '@/api/email'

export const useEmailStore = defineStore('email', () => {
  // ---------------------------------------------------------------------------
  // State
  // ---------------------------------------------------------------------------

  const emails = ref<EmailSummary[]>([])
  const selectedEmail = ref<EmailDetail | null>(null)
  const loading = ref(false)
  const syncing = ref(false)
  const sending = ref(false)
  const error = ref<string | null>(null)
  const totalCount = ref(0)
  const lastSyncAt = ref<string | null>(null)

  /** Whether the compose panel is open. */
  const composeOpen = ref(false)
  /** Pre-filled reply data for the compose panel. */
  const replyTo = ref<EmailDetail | null>(null)

  /** Active filter: 'all' | 'unread' | 'flagged'. */
  const filter = ref<'all' | 'unread' | 'flagged'>('all')

  // ---------------------------------------------------------------------------
  // Computed
  // ---------------------------------------------------------------------------

  const unreadCount = computed(() => emails.value.filter((e) => !e.is_seen).length)

  // ---------------------------------------------------------------------------
  // Actions
  // ---------------------------------------------------------------------------

  /** Sync emails from the mail server. */
  async function sync(days?: number): Promise<EmailSyncResult> {
    syncing.value = true
    error.value = null
    try {
      const result = await syncEmails(days)
      lastSyncAt.value = result.synced_at
      totalCount.value = result.total_count
      // Refresh list after sync
      await fetchEmails()
      return result
    } catch (e: unknown) {
      error.value = e instanceof Error ? e.message : String(e)
      throw e
    } finally {
      syncing.value = false
    }
  }

  /** Fetch email list from the local store. */
  async function fetchEmails(): Promise<void> {
    loading.value = true
    error.value = null
    try {
      const opts: { flagged_only?: boolean; unseen_only?: boolean } = {}
      if (filter.value === 'flagged') opts.flagged_only = true
      if (filter.value === 'unread') opts.unseen_only = true
      emails.value = await listEmails(opts)
    } catch (e: unknown) {
      error.value = e instanceof Error ? e.message : String(e)
    } finally {
      loading.value = false
    }
  }

  /** Select and load email detail. */
  async function selectEmail(uid: number): Promise<void> {
    loading.value = true
    error.value = null
    try {
      selectedEmail.value = await getEmailDetail(uid)
    } catch (e: unknown) {
      error.value = e instanceof Error ? e.message : String(e)
    } finally {
      loading.value = false
    }
  }

  /** Clear selected email (back to list). */
  function clearSelection(): void {
    selectedEmail.value = null
  }

  /** Toggle a flag on an email. */
  async function toggleFlag(
    uid: number,
    flag: 'seen' | 'flagged' | 'answered',
    value: boolean,
  ): Promise<void> {
    await updateEmailFlag(uid, flag, value)
    // Update local state
    const email = emails.value.find((e) => e.uid === uid)
    if (email) {
      if (flag === 'seen') email.is_seen = value
      if (flag === 'flagged') email.is_flagged = value
      if (flag === 'answered') email.is_answered = value
    }
    if (selectedEmail.value?.uid === uid) {
      if (flag === 'seen') selectedEmail.value.is_seen = value
      if (flag === 'flagged') selectedEmail.value.is_flagged = value
      if (flag === 'answered') selectedEmail.value.is_answered = value
    }
  }

  /** Send an email. */
  async function send(request: SendEmailRequest): Promise<void> {
    sending.value = true
    error.value = null
    try {
      await sendEmail(request)
      composeOpen.value = false
      replyTo.value = null
    } catch (e: unknown) {
      error.value = e instanceof Error ? e.message : String(e)
      throw e
    } finally {
      sending.value = false
    }
  }

  /** Open compose panel for a new email. */
  function openCompose(): void {
    replyTo.value = null
    composeOpen.value = true
  }

  /** Open compose panel for a reply. */
  function openReply(email: EmailDetail): void {
    replyTo.value = email
    composeOpen.value = true
  }

  /** Close compose panel. */
  function closeCompose(): void {
    composeOpen.value = false
    replyTo.value = null
  }

  /** Set the active filter and refresh. */
  async function setFilter(f: 'all' | 'unread' | 'flagged'): Promise<void> {
    filter.value = f
    await fetchEmails()
  }

  /** Test email connection. */
  async function testConnection(): Promise<EmailConnectionTestResult> {
    return await testEmailConnection()
  }

  /** Get email settings. */
  async function fetchSettings(): Promise<EmailSettingsInfo> {
    return await getEmailSettings()
  }

  /** Update email settings. */
  async function updateSettings(settings: EmailSettingsInfo): Promise<EmailSettingsInfo> {
    return await apiUpdateEmailSettings(settings)
  }

  /** Clear email cache. */
  async function clearCache(): Promise<ClearCacheResult> {
    return await clearEmailCache()
  }

  return {
    // State
    emails,
    selectedEmail,
    loading,
    syncing,
    sending,
    error,
    totalCount,
    lastSyncAt,
    composeOpen,
    replyTo,
    filter,
    // Computed
    unreadCount,
    // Actions
    sync,
    fetchEmails,
    selectEmail,
    clearSelection,
    toggleFlag,
    send,
    openCompose,
    openReply,
    closeCompose,
    setFilter,
    testConnection,
    fetchSettings,
    updateSettings,
    clearCache,
  }
})
