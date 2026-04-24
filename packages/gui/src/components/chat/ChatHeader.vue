<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import {
  ChevronDown,
  Check,
  Pencil,
  MessageSquare,
  MoreHorizontal,
  PanelLeftOpen,
  PanelLeftClose,
  PanelRightOpen,
  PanelRightClose,
} from 'lucide-vue-next'
import { useChatStore } from '@/stores/chat'
import { useSettingsStore } from '@/stores/settings'

const { t } = useI18n()
const chatStore = useChatStore()
const settingsStore = useSettingsStore()
const isEditingTitle = ref(false)
const draftTitle = ref('')

watch(
  () => chatStore.activeSession?.title,
  (title) => {
    draftTitle.value = title || ''
    isEditingTitle.value = false
  },
  { immediate: true },
)

const providerOptions = computed(() =>
  [...settingsStore.llmSettings.providers]
    .filter((provider) => provider.enabled)
    .sort((left, right) => left.priority - right.priority),
)

onMounted(async () => {
  if (settingsStore.llmSettings.providers.length === 0) {
    await settingsStore.loadLlmSettings()
  }
})

const emit = defineEmits<{
  (e: 'toggleWorkspace'): void
  (e: 'toggleSidebar'): void
}>()

function startEditingTitle(): void {
  if (!chatStore.activeSession) {
    return
  }
  draftTitle.value = chatStore.activeSession.title || ''
  isEditingTitle.value = true
}

async function saveTitle(): Promise<void> {
  if (!chatStore.activeSession) {
    return
  }
  await chatStore.renameSession(chatStore.activeSession.id, draftTitle.value)
  isEditingTitle.value = false
}
</script>

<template>
  <header
    class="h-16 border-b border-gray-200 flex items-center justify-between px-6 bg-white/90 backdrop-blur-sm flex-shrink-0 z-10"
  >
    <div class="flex items-center gap-3">
      <MessageSquare class="w-5 h-5 text-gray-400" />
      <template v-if="isEditingTitle && chatStore.activeSession">
        <input
          v-model="draftTitle"
          class="rounded-md border border-gray-300 px-2 py-1 text-sm font-semibold text-gray-800 outline-none focus:border-blue-400"
          :placeholder="t('chat.defaultTitle')"
          @keydown.enter.prevent="saveTitle"
          @blur="saveTitle"
        />
      </template>
      <h1 v-else class="font-semibold text-gray-800 text-base">
        {{ chatStore.activeSession?.title || t('chat.defaultTitle') }}
      </h1>
      <button
        v-if="chatStore.activeSession"
        class="p-1 text-gray-400 hover:text-gray-600 hover:bg-gray-100 rounded-md transition-colors duration-150 cursor-pointer"
        :title="t('chat.editTitle')"
        @click="isEditingTitle ? saveTitle() : startEditingTitle()"
      >
        <Check v-if="isEditingTitle" class="w-4 h-4" />
        <Pencil v-else class="w-4 h-4" />
      </button>
      <span
        class="w-2 h-2 rounded-full ml-1"
        :class="chatStore.isConnected ? 'bg-emerald-500' : 'bg-rose-500'"
      />
    </div>
    <div class="flex items-center gap-2">
      <label class="hidden md:flex items-center gap-2 text-sm text-gray-600">
        <span class="font-medium">{{ t('chat.providerLabel') }}</span>
        <div class="relative">
          <select
            class="min-w-[10rem] appearance-none rounded-lg border border-gray-300 bg-white px-3 py-2 pr-9 text-sm text-gray-700 shadow-sm outline-none transition focus:border-blue-500 focus:ring-2 focus:ring-blue-100"
            :value="chatStore.selectedProviderId ?? ''"
            @change="
              chatStore.updateActiveSessionPreferences({
                selected_provider_id: ($event.target as HTMLSelectElement).value || null,
              })
            "
          >
            <option value="">{{ t('chat.providerDefault') }}</option>
            <option v-for="provider in providerOptions" :key="provider.id" :value="provider.id">
              {{ provider.name || provider.id }}
            </option>
          </select>
          <ChevronDown
            class="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-gray-400"
          />
        </div>
      </label>

      <label class="hidden lg:flex items-center gap-2 text-sm text-gray-600">
        <span class="font-medium">{{ t('chat.fallbackLabel') }}</span>
        <div class="relative">
          <select
            class="min-w-[8rem] appearance-none rounded-lg border border-gray-300 bg-white px-3 py-2 pr-9 text-sm text-gray-700 shadow-sm outline-none transition focus:border-blue-500 focus:ring-2 focus:ring-blue-100"
            :value="chatStore.fallbackMode"
            @change="
              chatStore.updateActiveSessionPreferences({
                fallback_mode: ($event.target as HTMLSelectElement).value as 'manual' | 'auto',
              })
            "
          >
            <option value="manual">{{ t('chat.fallbackManual') }}</option>
            <option value="auto">{{ t('chat.fallbackAuto') }}</option>
          </select>
          <ChevronDown
            class="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-gray-400"
          />
        </div>
      </label>

      <!-- Sidebar toggle -->
      <button
        class="p-2 rounded-lg transition-colors duration-150 cursor-pointer"
        :class="
          chatStore.isSidebarCollapsed
            ? 'bg-blue-50 text-blue-600'
            : 'text-gray-400 hover:text-gray-600 hover:bg-gray-100'
        "
        :title="t('chat.toggleSidebar')"
        @click="emit('toggleSidebar')"
      >
        <PanelLeftOpen v-if="chatStore.isSidebarCollapsed" class="w-5 h-5" />
        <PanelLeftClose v-else class="w-5 h-5" />
      </button>
      <!-- More button -->
      <button
        class="p-2 text-gray-400 hover:text-gray-600 hover:bg-gray-100 rounded-lg transition-colors duration-150 cursor-pointer"
      >
        <MoreHorizontal class="w-5 h-5" />
      </button>
      <!-- Panel toggle -->
      <button
        class="p-2 rounded-lg transition-colors duration-150 cursor-pointer"
        :class="
          chatStore.isWorkspaceOpen
            ? 'bg-blue-50 text-blue-600'
            : 'text-gray-400 hover:text-gray-600 hover:bg-gray-100'
        "
        :title="t('chat.toggleWorkspace')"
        @click="emit('toggleWorkspace')"
      >
        <PanelRightClose v-if="chatStore.isWorkspaceOpen" class="w-5 h-5" />
        <PanelRightOpen v-else class="w-5 h-5" />
      </button>
    </div>
  </header>
</template>
