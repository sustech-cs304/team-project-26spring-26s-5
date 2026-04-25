<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import MarkdownIt from 'markdown-it'
import DOMPurify from 'dompurify'
import { Check, Pencil, RotateCcw, X } from 'lucide-vue-next'
import { useChatStore } from '@/stores/chat'
import { MESSAGE_STATUSES } from '@/stores/chatConstants'
import type { ChatMessage } from '@/stores/chatTypes'
import ChatToolBadges from './ChatToolBadges.vue'
import ChatTraceBlock from './ChatTraceBlock.vue'

const props = defineProps<{
  msg: ChatMessage
  isLast: boolean
}>()

const { t } = useI18n()
const chatStore = useChatStore()
const { locale } = useI18n()

const md = new MarkdownIt({ html: true, breaks: true, linkify: true })
const isEditing = ref(false)
const draftContent = ref(props.msg.content)

/** Cached Markdown → safe HTML. Recalculated only when msg.content changes. */
const renderedContent = computed(() =>
  props.msg.content ? DOMPurify.sanitize(md.render(props.msg.content)) : '',
)

const showTypingDots = computed(() => !props.msg.content && chatStore.isLoading && props.isLast)

const showCursor = computed(() => !!props.msg.content && chatStore.isLoading && props.isLast)

const showVersionTabs = computed(() => (props.msg.versionChoices?.length ?? 0) > 1)

const canEditMessage = computed(() => !!props.msg.canEdit && !chatStore.isLoading)

const canRetryMessage = computed(() => !!props.msg.canRetry && !chatStore.isLoading)

watch(
  () => props.msg.content,
  (content) => {
    if (!isEditing.value) {
      draftContent.value = content
    }
  },
)

function formatVersionLabel(versionIndex: number): string {
  return `V${versionIndex + 1}`
}

function startEditing(): void {
  draftContent.value = props.msg.content
  isEditing.value = true
}

function cancelEditing(): void {
  draftContent.value = props.msg.content
  isEditing.value = false
}

async function saveEdit(): Promise<void> {
  const content = draftContent.value.trim()
  if (!props.msg.nodeId || !content || content === props.msg.content) {
    isEditing.value = false
    return
  }
  await chatStore.editMessage(props.msg.nodeId, content, locale.value)
  isEditing.value = false
}

async function switchVersion(nodeId: string): Promise<void> {
  if (!props.msg.versionGroupId || nodeId === props.msg.selectedVersionId) {
    return
  }
  await chatStore.selectVersion(props.msg.versionGroupId, nodeId)
}

async function retryMessage(): Promise<void> {
  if (!props.msg.nodeId) {
    return
  }
  await chatStore.retryMessage(props.msg.nodeId, locale.value)
}
</script>

<template>
  <div class="flex flex-col" :class="msg.role === 'user' ? 'items-end' : 'items-start'">
    <div
      v-if="showVersionTabs"
      class="mb-2 flex max-w-[72%] flex-wrap gap-2"
      :class="msg.role === 'user' ? 'justify-end' : 'justify-start'"
    >
      <button
        v-for="choice in msg.versionChoices"
        :key="choice.nodeId"
        type="button"
        class="rounded-full border px-2.5 py-1 text-xs font-medium transition-colors"
        :class="
          choice.nodeId === msg.selectedVersionId
            ? 'border-blue-500 bg-blue-600 text-white'
            : 'border-gray-200 bg-white text-gray-600 hover:border-blue-300 hover:text-blue-700'
        "
        @click="switchVersion(choice.nodeId)"
      >
        {{ formatVersionLabel(choice.versionIndex) }}
      </button>
    </div>

    <!-- Tool call badges (assistant only) -->
    <ChatToolBadges
      v-if="msg.toolCalls && msg.toolCalls.length > 0 && msg.role === 'assistant'"
      :tool-calls="msg.toolCalls"
      class="mb-2 ml-1"
    />

    <!-- ReAct trace block -->
    <ChatTraceBlock
      v-if="msg.traceSteps && msg.traceSteps.length > 0 && msg.role === 'assistant'"
      :steps="msg.traceSteps"
      :loop-active="!!msg.loopActive"
      class="mb-2 w-full max-w-[72%]"
    />

    <!-- Message bubble -->
    <div
      class="max-w-[72%] px-6 py-4 text-[15px] leading-7"
      :class="
        msg.role === 'user'
          ? 'bg-blue-600 text-white rounded-2xl rounded-tr-sm shadow-sm'
          : 'bg-white border border-gray-100 shadow-sm text-gray-800 rounded-2xl rounded-tl-sm'
      "
    >
      <template v-if="isEditing">
        <textarea
          v-model="draftContent"
          class="min-h-28 w-full resize-y rounded-xl border border-gray-200 bg-white/90 px-3 py-2 text-[15px] leading-7 text-gray-800 outline-none ring-0"
        />
        <div class="mt-3 flex items-center justify-end gap-2">
          <button
            type="button"
            class="inline-flex items-center gap-1 rounded-full border border-gray-200 px-3 py-1.5 text-sm text-gray-600 transition-colors hover:border-gray-300 hover:text-gray-800"
            @click="cancelEditing"
          >
            <X class="h-4 w-4" />
            {{ t('chat.cancelEdit') }}
          </button>
          <button
            type="button"
            class="inline-flex items-center gap-1 rounded-full bg-blue-600 px-3 py-1.5 text-sm font-medium text-white transition-colors hover:bg-blue-700"
            @click="saveEdit"
          >
            <Check class="h-4 w-4" />
            {{ t('chat.saveEdit') }}
          </button>
        </div>
      </template>
      <template v-if="msg.role === 'user'">
        <div v-if="!isEditing" class="whitespace-pre-wrap leading-7 [word-break:break-word]">
          {{ msg.content }}
        </div>
      </template>
      <template v-else>
        <div
          v-if="renderedContent && !isEditing"
          class="chat-bubble-content prose prose-sm prose-gray max-w-none prose-p:my-3 prose-ul:my-3 prose-ol:my-3 prose-li:my-1.5"
          v-html="renderedContent"
        />
        <!-- Typing dots when empty and loading -->
        <span v-if="showTypingDots" class="inline-flex gap-1 items-center h-5">
          <span
            class="w-1.5 h-1.5 bg-gray-400 rounded-full animate-bounce"
            style="animation-delay: 0ms"
          />
          <span
            class="w-1.5 h-1.5 bg-gray-400 rounded-full animate-bounce"
            style="animation-delay: 150ms"
          />
          <span
            class="w-1.5 h-1.5 bg-gray-400 rounded-full animate-bounce"
            style="animation-delay: 300ms"
          />
        </span>
        <!-- Blinking cursor while streaming -->
        <span
          v-if="showCursor && !isEditing"
          class="inline-block w-1.5 h-[1em] bg-blue-500 animate-pulse ml-0.5 align-middle"
        />
      </template>
    </div>

    <div
      v-if="msg.nodeId && (canEditMessage || canRetryMessage) && !isEditing"
      class="mt-2 flex max-w-[72%] items-center gap-2 px-1"
      :class="msg.role === 'user' ? 'justify-end' : 'justify-start'"
    >
      <button
        v-if="canEditMessage"
        type="button"
        class="inline-flex items-center gap-1 rounded-full border border-gray-200 bg-white px-3 py-1.5 text-xs font-medium text-gray-600 transition-colors hover:border-blue-300 hover:text-blue-700"
        @click="startEditing"
      >
        <Pencil class="h-3.5 w-3.5" />
        {{ t('chat.editMessage') }}
      </button>
      <button
        v-if="canRetryMessage"
        type="button"
        class="inline-flex items-center gap-1 rounded-full border border-gray-200 bg-white px-3 py-1.5 text-xs font-medium text-gray-600 transition-colors hover:border-blue-300 hover:text-blue-700"
        @click="retryMessage"
      >
        <RotateCcw class="h-3.5 w-3.5" />
        {{ t('chat.retryMessage') }}
      </button>
    </div>

    <p
      v-if="msg.role === 'assistant' && msg.status === MESSAGE_STATUSES.INTERRUPTED"
      class="mt-2 px-2 text-sm text-gray-500"
    >
      {{ t('chat.interruptedHint') }}
    </p>
    <p
      v-else-if="msg.role === 'assistant' && msg.status === MESSAGE_STATUSES.FAILED"
      class="mt-2 px-2 text-sm text-red-600"
    >
      {{ t('chat.failedHint') }}
    </p>
  </div>
</template>

<style scoped>
.chat-bubble-content :deep(p + p) {
  margin-top: 0.65rem;
}

.chat-bubble-content :deep(ul),
.chat-bubble-content :deep(ol) {
  padding-left: 1.1rem;
}

.chat-bubble-content :deep(li) {
  line-height: 1.75;
}
</style>
