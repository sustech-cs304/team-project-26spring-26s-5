<script setup lang="ts">
import { computed, ref, toRef, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { Plus, Trash2 } from 'lucide-vue-next'
import { FALLBACK_MODES, type FallbackMode } from '@/api/agent'
import { createDefaultLlmSettings, type LlmSettingsResponse } from '@/api/settings'
import { useChatStore } from '@/stores/chat'
import { useSettingsStore } from '@/stores/settings'
import SettingsErrorDialog from './SettingsErrorDialog.vue'
import {
  normalizeProviderIds,
  type LlmSettingsValidationIssue,
  validateLlmSettings,
} from './llmSettingsValidation'
import { useSettingsErrorDialog } from './useSettingsErrorDialog'

const { t } = useI18n()
const chatStore = useChatStore()
const settingsStore = useSettingsStore()

const errorDialog = useSettingsErrorDialog(toRef(settingsStore, 'error'), {
  defaultSummary: () => t('settings.saveErrorSummary'),
})
const {
  visible: errorDialogVisible,
  summary: errorDialogSummary,
  hint: errorDialogHint,
  items: errorDialogItems,
  close: closeErrorDialog,
} = errorDialog

const preferenceErrorDialog = useSettingsErrorDialog(toRef(chatStore, 'error'), {
  defaultSummary: () => t('settings.extension.preferenceSaveFailureSummary'),
})
const {
  visible: preferenceErrorDialogVisible,
  summary: preferenceErrorDialogSummary,
  hint: preferenceErrorDialogHint,
  items: preferenceErrorDialogItems,
  close: closePreferenceErrorDialog,
} = preferenceErrorDialog

const fallbackOptions: Array<{
  value: FallbackMode
  labelKey: string
  descriptionKey: string
}> = [
  {
    value: FALLBACK_MODES.MANUAL,
    labelKey: 'chat.fallbackManual',
    descriptionKey: 'settings.extension.fallbackManualDescription',
  },
  {
    value: FALLBACK_MODES.AUTO,
    labelKey: 'chat.fallbackAuto',
    descriptionKey: 'settings.extension.fallbackAutoDescription',
  },
]

function providerReference(
  issue: Extract<
    LlmSettingsValidationIssue,
    | { code: 'provider-id-duplicate' | 'provider-api-key-required' }
    | {
        code:
          | 'provider-base-url-required'
          | 'provider-model-required'
          | 'provider-priority-invalid'
          | 'provider-enabled-required'
      }
  >,
): string {
  if ('providerName' in issue && issue.providerName) {
    const providerId = 'providerId' in issue ? issue.providerId : ''
    return t('settings.extension.providerReferenceNamed', {
      index: issue.index + 1,
      name: issue.providerName,
      id: providerId,
    })
  }
  if ('providerId' in issue && issue.providerId) {
    return t('settings.extension.providerReferenceId', {
      index: issue.index + 1,
      id: issue.providerId,
    })
  }
  return t('settings.extension.providerReferenceUnnamed', {
    index: issue.index + 1,
  })
}

function formatValidationIssue(issue: LlmSettingsValidationIssue): string {
  switch (issue.code) {
    case 'provider-id-required':
      return t('settings.extension.providerIdRequired', {
        provider: t('settings.extension.providerReferenceUnnamed', {
          index: issue.index + 1,
        }),
      })
    case 'provider-id-duplicate':
      return t('settings.extension.providerIdDuplicate', {
        provider: providerReference(issue),
        id: issue.providerId,
      })
    case 'provider-api-key-required':
      return t('settings.extension.providerApiKeyRequired', {
        provider: providerReference(issue),
      })
    case 'provider-name-required':
      return t('settings.extension.providerNameRequired', {
        provider: t('settings.extension.providerReferenceUnnamed', {
          index: issue.index + 1,
        }),
      })
    case 'provider-base-url-required':
      return t('settings.extension.providerBaseUrlRequired', {
        provider: providerReference(issue),
      })
    case 'provider-model-required':
      return t('settings.extension.providerModelRequired', {
        provider: providerReference(issue),
      })
    case 'provider-priority-invalid':
      return t('settings.extension.providerPriorityInvalid', {
        provider: providerReference(issue),
      })
    case 'provider-enabled-required':
      return t('settings.extension.providerEnabledRequired', {
        provider: providerReference(issue),
      })
  }
}

function cloneSettings(value: LlmSettingsResponse): LlmSettingsResponse {
  const clonedValue = JSON.parse(JSON.stringify(value)) as LlmSettingsResponse
  clonedValue.providers = normalizeProviderIds(clonedValue.providers)
  return clonedValue
}

const form = ref<LlmSettingsResponse>(cloneSettings(settingsStore.llmSettings))

watch(
  () => settingsStore.llmSettings,
  (value) => {
    form.value = cloneSettings(value)
  },
  { deep: true },
)

const sortedProviders = computed(() =>
  [...form.value.providers].sort((left, right) => left.priority - right.priority),
)

function addProvider(): void {
  const nextIdNumber = form.value.providers.reduce((maxValue, provider) => {
    const match = /^provider_(\d+)$/.exec(provider.id)
    if (!match) return maxValue
    return Math.max(maxValue, Number(match[1]))
  }, 0)
  const nextPriority = form.value.providers.length
  form.value.providers.push({
    id: `provider_${nextIdNumber + 1}`,
    name: '',
    priority: nextPriority,
    base_url: '',
    api_key: '',
    model: '',
    enabled: true,
  })
}

function removeProvider(index: number): void {
  form.value.providers.splice(index, 1)
}

function removeProviderByReference(
  providerToRemove: LlmSettingsResponse['providers'][number],
): void {
  const providerIndex = form.value.providers.findIndex(
    (candidate) => candidate === providerToRemove,
  )
  if (providerIndex >= 0) {
    removeProvider(providerIndex)
  }
}

function providerRowKey(
  provider: LlmSettingsResponse['providers'][number],
  providerIndex: number,
): string {
  return `${provider.id || 'provider'}-${provider.priority}-${providerIndex}`
}

async function handleSave(): Promise<void> {
  const validationIssues = validateLlmSettings(form.value)
  if (validationIssues.length > 0) {
    settingsStore.error = null
    errorDialog.open(validationIssues.map(formatValidationIssue), {
      summary: t('settings.extension.validationSummary'),
      hint: t('settings.extension.validationHint'),
    })
    return
  }

  await settingsStore.saveLlmSettings(form.value)
}

async function handleReset(): Promise<void> {
  await settingsStore.resetLlmSettingsToDefault()
  form.value = cloneSettings(settingsStore.llmSettings || createDefaultLlmSettings())
}

async function handleFallbackModeChange(mode: FallbackMode): Promise<void> {
  if (chatStore.fallbackMode === mode) {
    return
  }
  await chatStore.updateActiveSessionPreferences({ fallback_mode: mode })
}
</script>

<template>
  <div class="space-y-6">
    <div>
      <h2 class="text-base font-semibold text-gray-900 mb-1">
        {{ t('settings.extension.title') }}
      </h2>
      <p class="text-sm text-gray-500">{{ t('settings.extension.description') }}</p>
    </div>

    <div class="space-y-4">
      <div class="grid gap-4 md:grid-cols-2">
        <label class="space-y-2 text-sm text-gray-700">
          <span class="font-medium">{{ t('settings.extension.temperatureLabel') }}</span>
          <input
            v-model.number="form.temperature"
            type="number"
            min="0"
            max="2"
            step="0.1"
            class="w-full rounded-lg border border-gray-300 px-3 py-2"
          />
        </label>

        <label class="space-y-2 text-sm text-gray-700">
          <span class="font-medium">{{ t('settings.extension.maxIterationsLabel') }}</span>
          <input
            v-model.number="form.max_iterations"
            type="number"
            min="1"
            step="1"
            class="w-full rounded-lg border border-gray-300 px-3 py-2"
          />
        </label>
      </div>

      <label class="space-y-2 text-sm text-gray-700 block">
        <span class="font-medium">{{ t('settings.extension.systemPromptLabel') }}</span>
        <textarea
          v-model="form.system_prompt"
          rows="5"
          class="w-full rounded-lg border border-gray-300 px-3 py-2"
          :placeholder="t('settings.extension.systemPromptPlaceholder')"
        />
      </label>
    </div>

    <div class="space-y-4 rounded-xl border border-gray-200 p-4">
      <div>
        <h3 class="text-sm font-semibold text-gray-900">
          {{ t('settings.extension.preferencesTitle') }}
        </h3>
        <p class="text-sm text-gray-500">{{ t('settings.extension.preferencesDescription') }}</p>
      </div>

      <div class="space-y-3">
        <div>
          <h4 class="text-sm font-medium text-gray-900">
            {{ t('settings.extension.fallbackModeLabel') }}
          </h4>
          <p class="mt-1 text-sm text-gray-500">
            {{ t('settings.extension.fallbackModeDescription') }}
          </p>
        </div>

        <div class="grid gap-3 md:grid-cols-2">
          <button
            v-for="option in fallbackOptions"
            :key="option.value"
            :data-testid="`fallback-mode-${option.value}`"
            type="button"
            class="rounded-xl border px-4 py-3 text-left transition-colors"
            :class="
              chatStore.fallbackMode === option.value
                ? 'border-blue-300 bg-blue-50 text-blue-700'
                : 'border-gray-200 bg-white text-gray-700 hover:border-gray-300 hover:bg-gray-50'
            "
            @click="handleFallbackModeChange(option.value)"
          >
            <div class="text-sm font-semibold">{{ t(option.labelKey) }}</div>
            <p
              class="mt-1 text-xs leading-5"
              :class="
                chatStore.fallbackMode === option.value ? 'text-blue-600' : 'text-gray-500'
              "
            >
              {{ t(option.descriptionKey) }}
            </p>
          </button>
        </div>

        <p class="text-xs text-gray-500">
          {{
            chatStore.activeSessionId
              ? t('settings.extension.preferencesScopeSession')
              : t('settings.extension.preferencesScopeNextSession')
          }}
        </p>
      </div>
    </div>

    <div class="space-y-4">
      <div class="flex items-center justify-between gap-4">
        <div>
          <h3 class="text-sm font-semibold text-gray-900">
            {{ t('settings.extension.providersTitle') }}
          </h3>
          <p class="text-sm text-gray-500">{{ t('settings.extension.providersDescription') }}</p>
        </div>
        <button
          type="button"
          class="inline-flex items-center gap-2 rounded-lg border border-gray-300 px-3 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50"
          @click="addProvider"
        >
          <Plus class="h-4 w-4" />
          {{ t('settings.extension.addProvider') }}
        </button>
      </div>

      <div
        v-if="sortedProviders.length === 0"
        class="rounded-lg bg-gray-50 px-4 py-6 text-sm text-gray-500"
      >
        {{ t('settings.extension.emptyProviders') }}
      </div>

      <div
        v-for="(provider, providerIndex) in sortedProviders"
        :key="providerRowKey(provider, providerIndex)"
        class="rounded-xl border border-gray-200 p-4 space-y-4"
      >
        <div class="flex items-center justify-between gap-4">
          <div class="min-w-0">
            <h4 class="text-sm font-semibold text-gray-900">
              {{ provider.name || t('settings.extension.unnamedProvider') }}
            </h4>
            <p class="mt-1 text-xs text-gray-500">
              {{ t('settings.extension.providerIdLabel') }}: {{ provider.id }}
            </p>
          </div>
          <button
            type="button"
            class="inline-flex items-center gap-2 rounded-lg px-3 py-2 text-sm text-red-600 hover:bg-red-50"
            @click="removeProviderByReference(provider)"
          >
            <Trash2 class="h-4 w-4" />
            {{ t('common.remove') }}
          </button>
        </div>

        <div class="grid gap-4 md:grid-cols-2">
          <label class="space-y-2 text-sm text-gray-700">
            <span class="font-medium">{{ t('settings.extension.providerNameLabel') }}</span>
            <input
              v-model="provider.name"
              type="text"
              class="w-full rounded-lg border border-gray-300 px-3 py-2"
            />
          </label>

          <label class="space-y-2 text-sm text-gray-700">
            <span class="font-medium">{{ t('settings.extension.priorityLabel') }}</span>
            <input
              v-model.number="provider.priority"
              type="number"
              min="0"
              step="1"
              class="w-full rounded-lg border border-gray-300 px-3 py-2"
            />
          </label>

          <label
            class="space-y-2 text-sm text-gray-700 flex items-center gap-3 rounded-lg border border-gray-200 px-3 py-2 mt-7"
          >
            <input v-model="provider.enabled" type="checkbox" class="rounded border-gray-300" />
            <span class="font-medium">{{ t('settings.extension.enabledLabel') }}</span>
          </label>

          <label class="space-y-2 text-sm text-gray-700 md:col-span-2">
            <span class="font-medium">{{ t('settings.extension.baseUrlLabel') }}</span>
            <input
              v-model="provider.base_url"
              type="text"
              class="w-full rounded-lg border border-gray-300 px-3 py-2"
            />
          </label>

          <label class="space-y-2 text-sm text-gray-700">
            <span class="font-medium">{{ t('settings.extension.modelLabel') }}</span>
            <input
              v-model="provider.model"
              type="text"
              class="w-full rounded-lg border border-gray-300 px-3 py-2"
            />
          </label>

          <label class="space-y-2 text-sm text-gray-700">
            <span class="font-medium">{{ t('settings.extension.apiKeyLabel') }}</span>
            <input
              v-model="provider.api_key"
              type="password"
              class="w-full rounded-lg border border-gray-300 px-3 py-2"
            />
          </label>
        </div>
      </div>
    </div>

    <div class="flex flex-wrap items-center gap-3">
      <button
        type="button"
        class="inline-flex items-center justify-center rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-60"
        :disabled="settingsStore.isSaving"
        @click="handleSave"
      >
        {{ settingsStore.isSaving ? t('common.saving') : t('common.save') }}
      </button>

      <button
        type="button"
        class="inline-flex items-center justify-center rounded-lg border border-gray-300 px-4 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 disabled:cursor-not-allowed disabled:opacity-60"
        :disabled="settingsStore.isSaving || settingsStore.isResetting"
        @click="handleReset"
      >
        {{ settingsStore.isResetting ? t('common.resetting') : t('common.reset') }}
      </button>

      <p v-if="settingsStore.successMessage" class="text-sm text-green-600">
        {{ settingsStore.successMessage }}
      </p>
    </div>

    <SettingsErrorDialog
      :visible="errorDialogVisible"
      :title="t('settings.saveErrorTitle')"
      :summary="errorDialogSummary"
      :hint="errorDialogHint"
      :items="errorDialogItems"
      @close="closeErrorDialog"
    />

    <SettingsErrorDialog
      :visible="preferenceErrorDialogVisible"
      :title="t('settings.saveErrorTitle')"
      :summary="preferenceErrorDialogSummary"
      :hint="preferenceErrorDialogHint"
      :items="preferenceErrorDialogItems"
      @close="closePreferenceErrorDialog"
    />
  </div>
</template>
