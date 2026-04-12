<script setup lang="ts">
/**
 * WeekView — Panel B: 7-column week layout.
 *
 * Shows Mon–Sun columns for the current week with navigation arrows.
 * Tasks are placed in the column matching their due date.
 * Today's column is highlighted.
 */
import { ref, computed } from 'vue'
import type { DeadlineInfo } from '@/api/agent'
import {
  getWeekStart,
  getWeekDays,
  dateToStr,
  tasksForDate,
  todayDateStr,
  WEEKDAY_LABELS,
} from './deadlineUtils'
import TimelineCard from './TimelineCard.vue'

const props = defineProps<{ deadlines: DeadlineInfo[] }>()
const emit = defineEmits<{ 'toggle-complete': [id: string, completed: boolean] }>()

const weekOffset = ref(0)

const weekStart = computed(() => {
  const base = getWeekStart(new Date())
  const d = new Date(base)
  d.setDate(d.getDate() + weekOffset.value * 7)
  return d
})

const weekDays = computed(() => getWeekDays(weekStart.value))
const today = computed(() => todayDateStr())

function tasksFor(day: Date): DeadlineInfo[] {
  return tasksForDate(props.deadlines, dateToStr(day))
}

function prevWeek() {
  weekOffset.value--
}
function nextWeek() {
  weekOffset.value++
}
function goToday() {
  weekOffset.value = 0
}

function formatDayHeader(d: Date): string {
  return `${d.getMonth() + 1}/${d.getDate()}`
}
</script>

<template>
  <div class="flex h-full flex-col">
    <!-- Week navigation -->
    <div class="flex items-center justify-between border-b border-gray-200 px-3 py-2">
      <button class="rounded px-2 py-1 text-xs text-gray-500 hover:bg-gray-100" @click="prevWeek">
        ← Prev
      </button>
      <button
        class="rounded px-2 py-1 text-xs font-medium text-blue-600 hover:bg-blue-50"
        @click="goToday"
      >
        Today
      </button>
      <button class="rounded px-2 py-1 text-xs text-gray-500 hover:bg-gray-100" @click="nextWeek">
        Next →
      </button>
    </div>

    <!-- Column headers -->
    <div class="grid grid-cols-7 border-b border-gray-200">
      <div
        v-for="(day, i) in weekDays"
        :key="i"
        class="border-r border-gray-100 px-1 py-1.5 text-center text-[10px] last:border-r-0"
        :class="dateToStr(day) === today ? 'bg-blue-50 font-bold text-blue-700' : 'text-gray-500'"
      >
        <div>{{ WEEKDAY_LABELS[i] }}</div>
        <div class="text-xs">{{ formatDayHeader(day) }}</div>
      </div>
    </div>

    <!-- Columns with tasks -->
    <div class="grid flex-1 grid-cols-7 overflow-y-auto">
      <div
        v-for="(day, i) in weekDays"
        :key="i"
        class="border-r border-gray-100 p-1 last:border-r-0"
        :class="dateToStr(day) === today ? 'bg-blue-50/30' : ''"
      >
        <div class="space-y-1.5">
          <div v-for="task in tasksFor(day)" :key="task.id">
            <TimelineCard
              :task="task"
              @toggle-complete="(id, c) => emit('toggle-complete', id, c)"
            />
          </div>
          <div v-if="tasksFor(day).length === 0" class="py-4 text-center text-[10px] text-gray-300">
            —
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
