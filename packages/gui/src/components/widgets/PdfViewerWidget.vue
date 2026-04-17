<script setup lang="ts">
/**
 * PdfViewerWidget — embedded PDF viewer using PDF.js.
 * Displays a PDF at a given page, with navigation and zoom controls.
 */
import { ref, watch, onUnmounted, nextTick } from 'vue'
import { ChevronLeft, ChevronRight, ZoomIn, ZoomOut, X, FileText } from 'lucide-vue-next'
import * as pdfjsLib from 'pdfjs-dist'

// Set worker source for PDF.js
pdfjsLib.GlobalWorkerOptions.workerSrc = new URL(
  'pdfjs-dist/build/pdf.worker.mjs',
  import.meta.url
).toString()

interface Props {
  data?: {
    src: string
    page: number
    filename: string
  }
}

const props = defineProps<Props>()

const emit = defineEmits<{
  (e: 'close'): void
}>()

const canvasRef = ref<HTMLCanvasElement | null>(null)
const loading = ref(false)
const error = ref('')
const currentPage = ref(1)
const totalPages = ref(0)
const scale = ref(1.2)
let pdfDoc: pdfjsLib.PDFDocumentProxy | null = null

async function loadPdf(src: string) {
  if (!src) return
  loading.value = true
  error.value = ''
  pdfDoc = null
  totalPages.value = 0
  currentPage.value = 1

  try {
    const doc = await pdfjsLib.getDocument(src).promise
    pdfDoc = doc
    totalPages.value = doc.numPages
    await goToPage(props.data?.page ?? 1)
  } catch (e) {
    error.value = 'Failed to load PDF'
    loading.value = false
  }
}

async function goToPage(page: number) {
  if (!pdfDoc || page < 1 || page > totalPages.value) return

  const canvas = canvasRef.value
  if (!canvas) {
    loading.value = false
    return
  }

  loading.value = true
  try {
    const pageObj = await pdfDoc.getPage(page)
    const viewport = pageObj.getViewport({ scale: scale.value })

    const ctx = canvas.getContext('2d')
    if (!ctx) {
      loading.value = false
      return
    }

    canvas.width = viewport.width
    canvas.height = viewport.height

    await pageObj.render({
      canvasContext: ctx,
      viewport,
      canvas,
    }).promise

    currentPage.value = page
  } catch (e) {
    console.error('[PdfViewer] render error:', e)
  } finally {
    loading.value = false
  }
}

watch(
  () => props.data,
  async (newData) => {
    if (newData?.src) {
      await nextTick()
      try {
        await loadPdf(newData.src)
      } catch (err) {
        console.error('[PdfViewer] loadPdf error:', err)
        error.value = 'Failed to load PDF'
        loading.value = false
      }
    }
  },
  { immediate: true }
)

function prevPage() {
  goToPage(currentPage.value - 1)
}

function nextPage() {
  goToPage(currentPage.value + 1)
}

function zoomIn() {
  scale.value = Math.min(scale.value + 0.3, 3.0)
  goToPage(currentPage.value)
}

function zoomOut() {
  scale.value = Math.max(scale.value - 0.3, 0.5)
  goToPage(currentPage.value)
}

onUnmounted(() => {
  pdfDoc?.destroy()
})
</script>

<template>
  <div class="flex flex-col h-full bg-gray-100">
    <!-- Toolbar -->
    <div class="flex items-center justify-between px-4 py-2 bg-white border-b border-gray-200 flex-shrink-0">
      <div class="flex items-center gap-2 min-w-0">
        <button
          class="p-1.5 rounded hover:bg-gray-100 text-gray-500 flex-shrink-0"
          title="Back to results"
          @click="emit('close')"
        >
          <X class="w-4 h-4" />
        </button>
        <FileText class="w-4 h-4 text-blue-500 flex-shrink-0" />
        <span class="text-sm font-medium text-gray-800 truncate">
          {{ data?.filename || 'Policy PDF' }}
        </span>
      </div>

      <!-- Page navigation -->
      <div class="flex items-center gap-1 flex-shrink-0">
        <button
          class="p-1 rounded hover:bg-gray-100 text-gray-600 disabled:opacity-30"
          :disabled="currentPage <= 1"
          @click="prevPage"
        >
          <ChevronLeft class="w-4 h-4" />
        </button>
        <span class="text-xs text-gray-600 px-2">
          {{ currentPage }} / {{ totalPages }}
        </span>
        <button
          class="p-1 rounded hover:bg-gray-100 text-gray-600 disabled:opacity-30"
          :disabled="currentPage >= totalPages"
          @click="nextPage"
        >
          <ChevronRight class="w-4 h-4" />
        </button>
      </div>

      <!-- Zoom controls -->
      <div class="flex items-center gap-1 flex-shrink-0">
        <button
          class="p-1 rounded hover:bg-gray-100 text-gray-600 disabled:opacity-30"
          :disabled="scale <= 0.5"
          title="Zoom out"
          @click="zoomOut"
        >
          <ZoomOut class="w-4 h-4" />
        </button>
        <span class="text-xs text-gray-500 w-10 text-center">
          {{ Math.round(scale * 100) }}%
        </span>
        <button
          class="p-1 rounded hover:bg-gray-100 text-gray-600 disabled:opacity-30"
          :disabled="scale >= 3.0"
          title="Zoom in"
          @click="zoomIn"
        >
          <ZoomIn class="w-4 h-4" />
        </button>
      </div>
    </div>

    <!-- Canvas area -->
    <div class="flex-1 overflow-auto bg-gray-700 flex items-start justify-center p-4">
      <div v-if="loading" class="flex items-center justify-center h-full">
        <p class="text-white text-sm">Loading...</p>
      </div>
      <div v-else-if="error" class="flex items-center justify-center h-full">
        <p class="text-red-300 text-sm">{{ error }}</p>
      </div>
      <canvas
        v-show="!loading && !error"
        ref="canvasRef"
        class="shadow-lg"
      />
    </div>
  </div>
</template>
