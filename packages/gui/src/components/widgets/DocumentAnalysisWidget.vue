<script setup lang="ts">
import { computed } from 'vue'
import {
  FileText,
  Lightbulb,
  AlertCircle,
  BookOpen,
  Hash,
} from 'lucide-vue-next'

const props = defineProps<{
  data: Record<string, unknown>
}>()

const summary = computed(() => (props.data.summary as string) || '')
const keyPoints = computed(() =>
  Array.isArray(props.data.key_points) ? (props.data.key_points as string[]) : [],
)
const difficultConcepts = computed(() =>
  Array.isArray(props.data.difficult_concepts)
    ? (props.data.difficult_concepts as string[])
    : [],
)
const suggestedTopics = computed(() =>
  Array.isArray(props.data.suggested_topics)
    ? (props.data.suggested_topics as string[])
    : [],
)
const docType = computed(() => (props.data.doc_type as string) || 'text')
const originalLength = computed(() => (props.data.original_length as number) || 0)

const formattedLength = computed(() => {
  const len = originalLength.value
  if (len < 1000) return `${len} chars`
  if (len < 10000) return `${(len / 1000).toFixed(1)}K chars`
  return `${(len / 1000).toFixed(0)}K chars`
})
</script>

<template>
  <div class="p-4 space-y-6 overflow-y-auto max-h-full">
    <!-- Header -->
    <div class="flex items-center justify-between">
      <div class="flex items-center gap-2">
        <FileText class="w-5 h-5 text-purple-600" />
        <h3 class="font-semibold text-gray-800">Document Analysis</h3>
      </div>
      <div class="flex items-center gap-2">
        <span class="text-xs text-gray-400 bg-gray-100 px-2 py-0.5 rounded uppercase">
          {{ docType }}
        </span>
        <span class="text-xs text-gray-400 bg-gray-100 px-2 py-0.5 rounded">
          {{ formattedLength }}
        </span>
      </div>
    </div>

    <!-- Summary Section -->
    <div v-if="summary">
      <h4 class="flex items-center gap-2 text-sm font-medium text-gray-700 mb-2">
        <BookOpen class="w-4 h-4 text-purple-500" />
        Summary
      </h4>
      <div
        class="bg-purple-50 border-l-3 border-purple-400 rounded-r-lg p-4 text-sm text-gray-700"
      >
        <p class="whitespace-pre-wrap">{{ summary }}</p>
      </div>
    </div>

    <!-- Key Points Section -->
    <div v-if="keyPoints.length > 0">
      <h4 class="flex items-center gap-2 text-sm font-medium text-gray-700 mb-2">
        <Lightbulb class="w-4 h-4 text-yellow-500" />
        Key Points
      </h4>
      <div class="space-y-2">
        <div
          v-for="(point, index) in keyPoints"
          :key="index"
          class="flex gap-3 p-3 bg-white border border-gray-200 rounded-lg text-sm"
        >
          <span
            class="flex-shrink-0 w-6 h-6 flex items-center justify-center bg-yellow-100 text-yellow-700 text-xs font-medium rounded-full"
          >
            {{ index + 1 }}
          </span>
          <p class="text-gray-700">{{ point }}</p>
        </div>
      </div>
    </div>

    <!-- Difficult Concepts Section -->
    <div v-if="difficultConcepts.length > 0">
      <h4 class="flex items-center gap-2 text-sm font-medium text-gray-700 mb-2">
        <AlertCircle class="w-4 h-4 text-orange-500" />
        Concepts to Review
      </h4>
      <div class="flex flex-wrap gap-2">
        <span
          v-for="(concept, index) in difficultConcepts"
          :key="index"
          class="px-3 py-1 bg-orange-50 text-orange-700 text-sm rounded-full border border-orange-200"
        >
          {{ concept }}
        </span>
      </div>
    </div>

    <!-- Suggested Topics Section -->
    <div v-if="suggestedTopics.length > 0">
      <h4 class="flex items-center gap-2 text-sm font-medium text-gray-700 mb-2">
        <Hash class="w-4 h-4 text-green-500" />
        Suggested Study Topics
      </h4>
      <div class="flex flex-wrap gap-2">
        <span
          v-for="(topic, index) in suggestedTopics"
          :key="index"
          class="px-3 py-1 bg-green-50 text-green-700 text-sm rounded-full border border-green-200"
        >
          {{ topic }}
        </span>
      </div>
    </div>

    <!-- Empty State -->
    <div
      v-if="!summary && keyPoints.length === 0 && difficultConcepts.length === 0"
      class="flex flex-col items-center justify-center py-12 text-gray-400"
    >
      <FileText class="w-12 h-12 mb-2" />
      <p class="text-sm">No analysis available</p>
    </div>
  </div>
</template>
