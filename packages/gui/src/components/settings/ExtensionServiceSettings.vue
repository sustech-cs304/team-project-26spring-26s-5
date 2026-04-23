<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { Plus, Trash2 } from 'lucide-vue-next'
import { createDefaultLlmSettings, type LlmSettingsResponse } from '@/api/settings'
import { useSettingsStore } from '@/stores/settings'

const { t } = useI18n()
const settingsStore = useSettingsStore()

function cloneSettings(value: LlmSettingsResponse): LlmSettingsResponse {
  return JSON.parse(JSON.stringify(value)) as LlmSettingsResponse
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
  const nextPriority = form.value.providers.length
  form.value.providers.push({
    id: `provider_${nextPriority + 1}`,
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

async function handleSave(): Promise<void> {
  await settingsStore.saveLlmSettings(form.value)
}

async function handleReset(): Promise<void> {
  await settingsStore.resetLlmSettingsToDefault()
  form.value = cloneSettings(settingsStore.llmSettings || createDefaultLlmSettings())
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

    <section class="rounded-xl border border-gray-200 bg-white p-5 space-y-4">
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
    </section>

    <section class="rounded-xl border border-gray-200 bg-white p-5 space-y-4">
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
        v-for="provider in sortedProviders"
        :key="provider.id"
        class="rounded-xl border border-gray-200 p-4 space-y-4"
      >
        <div class="flex items-center justify-between gap-4">
          <h4 class="text-sm font-semibold text-gray-900">
            {{ provider.name || provider.id || t('settings.extension.unnamedProvider') }}
          </h4>
          <button
            type="button"
            class="inline-flex items-center gap-2 rounded-lg px-3 py-2 text-sm text-red-600 hover:bg-red-50"
            @click="
              removeProvider(form.providers.findIndex((candidate) => candidate.id === provider.id))
            "
          >
            <Trash2 class="h-4 w-4" />
            {{ t('common.remove') }}
          </button>
        </div>

        <div class="grid gap-4 md:grid-cols-2">
          <label class="space-y-2 text-sm text-gray-700">
            <span class="font-medium">{{ t('settings.extension.providerIdLabel') }}</span>
            <input
              v-model="provider.id"
              type="text"
              class="w-full rounded-lg border border-gray-300 px-3 py-2"
            />
          </label>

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
    </section>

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
      <p v-if="settingsStore.error" class="text-sm text-red-600">
        {{ settingsStore.error }}
      </p>
    </div>
  </div>
</template>
