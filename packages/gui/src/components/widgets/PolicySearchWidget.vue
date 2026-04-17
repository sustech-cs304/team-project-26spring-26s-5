<script setup lang="ts">
/**
 * PolicySearchWidget — displays structured policy search results in the
 * right-side workspace panel, with an embedded PDF viewer.
 *
 * Two views:
 * - 'list': shows result cards
 * - 'pdf': shows PdfViewerWidget for the selected result
 */
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { FileText, ExternalLink, Copy, ArrowLeft } from 'lucide-vue-next'
import PdfViewerWidget from './PdfViewerWidget.vue'

interface PolicySearchResult {
  title: string
  page: number
  section: string
  snippet: string
  chunk_id: string
  source_path?: string
  score?: number
}

interface PolicySearchWidgetData {
  query: string
  results: PolicySearchResult[]
  totalCount: number
}

const props = defineProps<{
  data?: PolicySearchWidgetData
}>()

const { t } = useI18n()

// View state: 'list' | 'pdf'
const view = ref<'list' | 'pdf'>('list')
const selectedResult = ref<PolicySearchResult | null>(null)

// Current base URL for PDF files
const PDF_BASE_URL = 'http://localhost:8000/files/pdfs'

const results = computed(() => props.data?.results ?? [])
const query = computed(() => props.data?.query ?? '')
const totalCount = computed(() => props.data?.totalCount ?? 0)

function getPdfUrl(result: PolicySearchResult): string {
  if (!result.source_path) return ''
  // Extract filename from absolute path, e.g. "/path/to/pdfs/00-xxx.pdf" -> "00-xxx.pdf"
  const parts = result.source_path.split('/')
  const filename = parts[parts.length - 1]
  return `${PDF_BASE_URL}/${encodeURIComponent(filename!)}`
}

function formatCitation(result: PolicySearchResult): string {
  const pagePart = result.page > 0 ? `p.${result.page}` : ''
  const parts = [result.title, pagePart, result.section].filter(Boolean)
  return parts.join(' | ')
}

function copyCitation(result: PolicySearchResult): void {
  navigator.clipboard.writeText(formatCitation(result))
}

function openPdf(result: PolicySearchResult): void {
  selectedResult.value = result
  view.value = 'pdf'
}

function closePdf(): void {
  view.value = 'list'
  selectedResult.value = null
}

function getPdfViewerData(result: PolicySearchResult) {
  const src = getPdfUrl(result)
  const filename = result.source_path?.split('/').pop() ?? result.title
  return {
    src,
    page: result.page,
    filename,
  }
}
</script>

<template>
  <!-- PDF view -->
  <PdfViewerWidget
    v-if="view === 'pdf' && selectedResult"
    :data="getPdfViewerData(selectedResult)"
    @close="closePdf"
  />

  <!-- List view -->
  <div v-else class="flex flex-col h-full">
    <!-- Header -->
    <div v-if="query" class="px-4 py-3 border-b border-gray-200 bg-white flex-shrink-0">
      <p class="text-xs text-gray-500 mb-1">{{ totalCount }} result{{ totalCount !== 1 ? 's' : '' }}</p>
      <p class="text-sm font-medium text-gray-800 line-clamp-2">"{{ query }}"</p>
    </div>

    <!-- Results list -->
    <div v-if="results.length > 0" class="flex-1 overflow-y-auto divide-y divide-gray-100">
      <div
        v-for="(result, index) in results"
        :key="result.chunk_id"
        class="p-4 hover:bg-blue-50 transition-colors cursor-pointer"
      >
        <!-- Title row -->
        <div class="flex items-start gap-2 mb-1">
          <FileText class="w-4 h-4 text-blue-500 mt-0.5 flex-shrink-0" />
          <div class="flex-1 min-w-0">
            <p class="text-sm font-semibold text-gray-900 truncate">{{ result.title }}</p>
            <p class="text-xs text-gray-500 mt-0.5">
              <span class="inline-block bg-blue-100 text-blue-700 px-1.5 py-0.5 rounded font-medium">
                [{{ index + 1 }}]
              </span>
              <span v-if="result.page > 0" class="ml-2">p.{{ result.page }}</span>
              <span v-if="result.section" class="ml-2 text-gray-400">· {{ result.section }}</span>
            </p>
          </div>
        </div>

        <!-- Snippet -->
        <p class="text-xs text-gray-600 leading-relaxed mt-2 line-clamp-4">{{ result.snippet }}</p>

        <!-- Actions -->
        <div class="flex items-center gap-3 mt-2">
          <button
            class="flex items-center gap-1 text-xs text-gray-500 hover:text-blue-600 transition-colors"
            @click.stop="copyCitation(result)"
          >
            <Copy class="w-3 h-3" />
            <span>{{ t('widgets.policySearch.copy') }}</span>
          </button>
          <button
            v-if="result.source_path"
            class="flex items-center gap-1 text-xs text-gray-500 hover:text-blue-600 transition-colors"
            @click.stop="openPdf(result)"
          >
            <ExternalLink class="w-3 h-3" />
            <span>{{ t('widgets.policySearch.open') }}</span>
          </button>
        </div>
      </div>
    </div>

    <!-- Empty state -->
    <div v-else class="flex-1 flex flex-col items-center justify-center text-gray-400 p-8">
      <FileText class="w-12 h-12 mb-3 opacity-30" />
      <p class="text-sm text-center">{{ t('widgets.policySearch.empty') }}</p>
    </div>
  </div>
</template>
