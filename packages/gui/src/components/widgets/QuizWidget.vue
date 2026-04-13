<script setup lang="ts">
import { computed, ref } from 'vue'
import { HelpCircle, CheckCircle2, XCircle, RotateCcw, Eye, EyeOff, Loader2 } from 'lucide-vue-next'
import {
  evaluateQuiz,
  type QuizQuestionForEval,
  type QuizEvaluationResult,
  type QuestionEvaluation,
} from '@/api/agent'

interface QuizQuestion {
  id: number
  type: 'multiple_choice' | 'true_false' | 'fill_blank' | 'short_answer'
  question: string
  options: string[] | null
  correct_answer: string
  explanation: string | null
}

const props = defineProps<{
  data: Record<string, unknown>
}>()

// State
const userAnswers = ref<Record<number, string>>({})
const submitted = ref(false)
const showAnswers = ref(false)
const isEvaluating = ref(false)
const useAiGrading = ref(true)
const evaluationResults = ref<Record<string, QuestionEvaluation>>({})

// Computed
const title = computed(() => (props.data.title as string) || '练习题')
const questions = computed<QuizQuestion[]>(() => {
  const q = props.data.questions
  return Array.isArray(q) ? (q as QuizQuestion[]) : []
})
const metadata = computed(() => (props.data.metadata as Record<string, unknown>) || {})
const quizType = computed(() => (metadata.value.quiz_type as string) || 'mixed')
const totalQuestions = computed(() => questions.value.length)

const answeredCount = computed(() => {
  return questions.value.filter((q) => userAnswers.value[q.id] !== undefined).length
})

const allAnswered = computed(() => answeredCount.value >= totalQuestions.value)

// Compute score considering evaluation results for short_answer and fill_blank
const correctCount = computed(() => {
  if (!submitted.value) return 0
  return questions.value.filter((q) => {
    const eval_ = evaluationResults.value[String(q.id)]
    if (q.type === 'short_answer' && eval_) {
      return eval_.score >= (q.score ?? 10) * 0.5 // half credit threshold
    }
    if (q.type === 'fill_blank' && eval_) {
      return eval_.score >= (q.score ?? 5) * 0.5
    }
    return userAnswers.value[q.id] === q.correct_answer
  }).length
})

const totalScore = computed(() => {
  if (!submitted.value) return 0
  return questions.value.reduce((sum, q) => {
    const eval_ = evaluationResults.value[String(q.id)]
    if (q.type === 'short_answer' && eval_) {
      return sum + eval_.score
    }
    if (q.type === 'fill_blank' && eval_) {
      return sum + eval_.score
    }
    const questionScore =
      q.score ??
      (q.type === 'multiple_choice'
        ? 3
        : q.type === 'true_false'
          ? 1
          : q.type === 'fill_blank'
            ? 5
            : 10)
    return sum + (userAnswers.value[q.id] === q.correct_answer ? questionScore : 0)
  }, 0)
})

const maxScore = computed(() => {
  return questions.value.reduce((sum, q) => {
    const eval_ = evaluationResults.value[String(q.id)]
    if (eval_ && eval_.total_score_included === false) return sum
    return (
      sum +
      (q.score ??
        (q.type === 'multiple_choice'
          ? 3
          : q.type === 'true_false'
            ? 1
            : q.type === 'fill_blank'
              ? 5
              : 10))
    )
  }, 0)
})

const scorePercent = computed(() => {
  if (maxScore.value === 0) return 0
  return Math.round((totalScore.value / maxScore.value) * 100)
})

const scoreText = computed(() => {
  if (maxScore.value === 0) return '0/0'
  return `${totalScore.value}/${maxScore.value}`
})

// Helpers
function isCorrect(question: QuizQuestion): boolean | null {
  if (!submitted.value) return null
  if (question.type === 'short_answer') {
    const eval_ = evaluationResults.value[String(question.id)]
    if (eval_) return eval_.score >= (question.score ?? 10) * 0.5
    return null
  }
  if (question.type === 'fill_blank') {
    const eval_ = evaluationResults.value[String(question.id)]
    if (eval_) return eval_.score >= (question.score ?? 5) * 0.5
    return null
  }
  return userAnswers.value[question.id] === question.correct_answer
}

function selectAnswer(questionId: number, answer: string): void {
  if (submitted.value) return
  userAnswers.value[questionId] = answer
}

async function submitQuiz(): Promise<void> {
  if (isEvaluating.value) return

  // Prepare user answers in the format expected by API
  const userAnswersForApi: Record<string, string> = {}
  for (const [k, v] of Object.entries(userAnswers.value)) {
    userAnswersForApi[k] = v
  }

  // Call evaluation API
  isEvaluating.value = true
  let evaluationFailed = false
  try {
    const questionsForApi: QuizQuestionForEval[] = questions.value.map((q) => ({
      id: q.id,
      type: q.type,
      question: q.question,
      options: q.options,
      correct_answer: q.correct_answer,
      explanation: q.explanation,
      score:
        q.score ??
        (q.type === 'multiple_choice'
          ? 3
          : q.type === 'true_false'
            ? 1
            : q.type === 'fill_blank'
              ? 5
              : 10),
    }))

    const result: QuizEvaluationResult = await evaluateQuiz(
      questionsForApi,
      userAnswersForApi,
      useAiGrading.value,
    )
    evaluationResults.value = result.evaluations
  } catch (err) {
    console.error('Evaluation failed:', err)
    const errorMessage = err instanceof Error ? err.message : String(err)
    console.error('Error details:', errorMessage)
    evaluationFailed = true
  } finally {
    isEvaluating.value = false
    submitted.value = true
    showAnswers.value = true
  }

  // If evaluation failed, mark all short_answer and fill_blank questions so they show a friendly message
  if (evaluationFailed) {
    for (const q of questions.value) {
      if (
        (q.type === 'short_answer' || q.type === 'fill_blank') &&
        !evaluationResults.value[String(q.id)]
      ) {
        evaluationResults.value[String(q.id)] = {
          score: 0,
          standard_answer: q.correct_answer,
          analysis: '（评估服务暂时不可用，请查看参考答案后自行评判）',
          total_score_included: q.type === 'short_answer' ? false : true,
        }
      }
    }
  }
}

function resetQuiz(): void {
  userAnswers.value = {}
  submitted.value = false
  showAnswers.value = false
  evaluationResults.value = {}
}

function toggleShowAnswers(): void {
  showAnswers.value = !showAnswers.value
}

function getQuestionState(question: QuizQuestion): 'correct' | 'wrong' | 'unanswered' {
  if (!submitted.value) return 'unanswered'
  const correct = isCorrect(question)
  return correct === true ? 'correct' : correct === false ? 'wrong' : 'unanswered'
}

function getEvaluation(questionId: number): QuestionEvaluation | null {
  return evaluationResults.value[String(questionId)] || null
}
</script>

<template>
  <div class="flex flex-col h-full bg-gray-50">
    <!-- Header -->
    <div class="bg-white border-b border-gray-200 px-4 py-3 flex-shrink-0">
      <div class="flex items-center justify-between mb-2">
        <div class="flex items-center gap-2">
          <HelpCircle class="w-5 h-5 text-purple-600" />
          <h3 class="font-semibold text-gray-800">{{ title }}</h3>
        </div>
        <button
          v-if="submitted"
          class="flex items-center gap-1 text-xs text-gray-500 hover:text-gray-700 px-2 py-1 rounded border border-gray-200 hover:bg-gray-50 transition-colors"
          @click="toggleShowAnswers"
        >
          <component :is="showAnswers ? EyeOff : Eye" class="w-3.5 h-3.5" />
          {{ showAnswers ? '隐藏答案' : '显示答案' }}
        </button>
      </div>

      <!-- Progress bar -->
      <div class="flex items-center gap-3">
        <div class="flex-1 h-2 bg-gray-200 rounded-full overflow-hidden">
          <div
            class="h-full bg-purple-500 transition-all duration-300"
            :style="{ width: `${(answeredCount / totalQuestions) * 100}%` }"
          />
        </div>
        <span class="text-xs text-gray-500 font-medium shrink-0">
          {{ answeredCount }}/{{ totalQuestions }}
        </span>
      </div>

      <!-- Score (shown after submit) -->
      <div v-if="submitted" class="mt-3 flex items-center gap-3">
        <div
          class="flex-1 p-3 rounded-lg text-center"
          :class="
            scorePercent >= 80
              ? 'bg-green-50 border border-green-200'
              : scorePercent >= 60
                ? 'bg-yellow-50 border border-yellow-200'
                : 'bg-red-50 border border-red-200'
          "
        >
          <div
            class="text-2xl font-bold"
            :class="
              scorePercent >= 80
                ? 'text-green-600'
                : scorePercent >= 60
                  ? 'text-yellow-600'
                  : 'text-red-600'
            "
          >
            {{ scorePercent }}%
          </div>
          <div class="text-xs text-gray-500">得分 ({{ scoreText }})</div>
        </div>
        <button
          class="flex items-center gap-1.5 px-3 py-2 bg-white border border-gray-200 rounded-lg text-sm text-gray-600 hover:bg-gray-50 transition-colors"
          @click="resetQuiz"
        >
          <RotateCcw class="w-4 h-4" />
          重新答题
        </button>
      </div>

      <!-- Quiz type badge -->
      <div class="mt-2 flex gap-2">
        <span
          class="px-2 py-0.5 text-xs rounded-full"
          :class="{
            'bg-blue-50 text-blue-600': quizType === 'multiple_choice',
            'bg-green-50 text-green-600': quizType === 'true_false',
            'bg-orange-50 text-orange-600': quizType === 'fill_blank',
            'bg-purple-50 text-purple-600': quizType === 'short_answer',
            'bg-gray-50 text-gray-600': quizType === 'mixed',
          }"
        >
          {{
            quizType === 'multiple_choice'
              ? '单选题'
              : quizType === 'true_false'
                ? '判断题'
                : quizType === 'fill_blank'
                  ? '填空题'
                  : quizType === 'short_answer'
                    ? '简答题'
                    : '混合题型'
          }}
        </span>
      </div>
    </div>

    <!-- Questions list -->
    <div class="flex-1 overflow-y-auto p-4 space-y-4">
      <div
        v-if="questions.length === 0"
        class="flex flex-col items-center justify-center py-12 text-gray-400"
      >
        <HelpCircle class="w-12 h-12 mb-2" />
        <p class="text-sm">暂无题目</p>
      </div>

      <div
        v-for="(question, index) in questions"
        v-else
        :key="question.id"
        class="bg-white rounded-xl border transition-all duration-200"
        :class="{
          'border-green-300 bg-green-50': getQuestionState(question) === 'correct',
          'border-red-300 bg-red-50': getQuestionState(question) === 'wrong',
          'border-gray-200': getQuestionState(question) === 'unanswered',
        }"
      >
        <!-- Question header -->
        <div class="p-4 border-b border-gray-100">
          <div class="flex items-start gap-3">
            <span
              class="flex-shrink-0 w-7 h-7 flex items-center justify-center rounded-full text-xs font-medium"
              :class="{
                'bg-green-100 text-green-700': getQuestionState(question) === 'correct',
                'bg-red-100 text-red-700': getQuestionState(question) === 'wrong',
                'bg-purple-100 text-purple-700': getQuestionState(question) === 'unanswered',
              }"
            >
              {{ index + 1 }}
            </span>
            <div class="flex-1 min-w-0">
              <p class="text-sm text-gray-800 font-medium leading-relaxed whitespace-pre-wrap">
                {{ question.question }}
              </p>
              <span
                class="inline-block mt-1.5 px-2 py-0.5 text-xs rounded-full"
                :class="{
                  'bg-blue-50 text-blue-600': question.type === 'multiple_choice',
                  'bg-green-50 text-green-600': question.type === 'true_false',
                  'bg-orange-50 text-orange-600': question.type === 'fill_blank',
                  'bg-purple-50 text-purple-600': question.type === 'short_answer',
                }"
              >
                {{
                  question.type === 'multiple_choice'
                    ? '单选题'
                    : question.type === 'true_false'
                      ? '判断题'
                      : question.type === 'fill_blank'
                        ? '填空题'
                        : '简答题'
                }}
                {{
                  question.score ??
                  (question.type === 'multiple_choice'
                    ? 3
                    : question.type === 'true_false'
                      ? 1
                      : question.type === 'fill_blank'
                        ? 5
                        : 10)
                }}分
              </span>
              <!-- fill_blank and short_answer score badge -->
              <span
                v-if="
                  submitted &&
                  (question.type === 'fill_blank' || question.type === 'short_answer') &&
                  getEvaluation(question.id)
                "
                class="inline-block ml-1.5 px-2 py-0.5 text-xs rounded-full"
                :class="
                  getEvaluation(question.id)!.score >= 7
                    ? 'bg-green-100 text-green-700'
                    : getEvaluation(question.id)!.score >= 5
                      ? 'bg-yellow-100 text-yellow-700'
                      : 'bg-red-100 text-red-700'
                "
              >
                {{ getEvaluation(question.id)!.score }}/{{
                  question.score ?? (question.type === 'fill_blank' ? 5 : 10)
                }}
              </span>
            </div>
            <!-- Result icon -->
            <div v-if="submitted" class="flex-shrink-0">
              <CheckCircle2 v-if="isCorrect(question) === true" class="w-5 h-5 text-green-600" />
              <XCircle v-else-if="isCorrect(question) === false" class="w-5 h-5 text-red-600" />
            </div>
          </div>
        </div>

        <!-- Options (for multiple_choice and true_false) -->
        <div
          v-if="question.type === 'multiple_choice' || question.type === 'true_false'"
          class="p-4 space-y-2"
        >
          <button
            v-for="(option, optIndex) in question.options"
            :key="optIndex"
            class="w-full flex items-center gap-3 p-3 rounded-lg border text-left transition-all duration-150"
            :class="{
              'border-green-300 bg-green-100': showAnswers && option === question.correct_answer,
              'border-red-300 bg-red-100':
                showAnswers &&
                userAnswers[question.id] === option &&
                option !== question.correct_answer,
              'border-blue-300 bg-blue-50': !showAnswers && userAnswers[question.id] === option,
              'border-gray-200 hover:border-purple-300 hover:bg-purple-50':
                !showAnswers && userAnswers[question.id] !== option,
              'border-gray-200 cursor-default': submitted && userAnswers[question.id] !== option,
            }"
            :disabled="submitted"
            @click="selectAnswer(question.id, option)"
          >
            <span
              class="flex-shrink-0 w-5 h-5 rounded-full border-2 flex items-center justify-center transition-colors"
              :class="{
                'border-green-500 bg-green-500': showAnswers && option === question.correct_answer,
                'border-red-500 bg-red-500':
                  showAnswers &&
                  userAnswers[question.id] === option &&
                  option !== question.correct_answer,
                'border-blue-500 bg-blue-500': !showAnswers && userAnswers[question.id] === option,
                'border-gray-300': !showAnswers && userAnswers[question.id] !== option,
                'border-gray-300 bg-gray-100': submitted && userAnswers[question.id] !== option,
              }"
            >
              <span
                v-if="!showAnswers && userAnswers[question.id] === option"
                class="w-2 h-2 rounded-full bg-white"
              />
              <CheckCircle2
                v-if="showAnswers && option === question.correct_answer"
                class="w-3 h-3 text-white"
              />
            </span>
            <span
              class="text-sm"
              :class="{
                'text-green-700 font-medium': showAnswers && option === question.correct_answer,
                'text-red-700':
                  showAnswers &&
                  userAnswers[question.id] === option &&
                  option !== question.correct_answer,
                'text-gray-700':
                  !showAnswers ||
                  (userAnswers[question.id] !== option && option !== question.correct_answer),
              }"
            >
              {{ option }}
            </span>
          </button>
        </div>

        <!-- Fill in blank and short answer input -->
        <div v-if="question.type === 'fill_blank' || question.type === 'short_answer'" class="p-4">
          <!-- User's answer -->
          <div v-if="!submitted" class="mb-3">
            <textarea
              v-model="userAnswers[question.id]"
              class="w-full p-3 border border-gray-200 rounded-lg text-sm resize-none focus:outline-none focus:ring-2 focus:ring-purple-300 focus:border-purple-300 transition-colors"
              rows="3"
              :placeholder="
                question.type === 'fill_blank' ? '请填入空白处的答案...' : '请输入你的答案...'
              "
            />
          </div>

          <!-- Submitted state: show user answer + evaluation -->
          <div v-if="submitted">
            <!-- User's submitted answer -->
            <div class="mb-3 p-3 bg-gray-50 border border-gray-200 rounded-lg">
              <div class="text-xs text-gray-500 mb-1">你的答案</div>
              <div class="text-sm text-gray-700 whitespace-pre-wrap">
                {{ userAnswers[question.id] || '（未作答）' }}
              </div>
            </div>

            <!-- Evaluation result -->
            <div v-if="isEvaluating" class="flex items-center justify-center py-4 text-gray-400">
              <Loader2 class="w-5 h-5 animate-spin mr-2" />
              <span class="text-sm">AI 评分中...</span>
            </div>
            <template v-else-if="getEvaluation(question.id)">
              <!-- Standard answer -->
              <div class="mb-2 p-3 bg-green-50 border border-green-200 rounded-lg">
                <div class="text-xs text-green-600 font-medium mb-1">参考答案</div>
                <div class="text-sm text-green-700">
                  {{ getEvaluation(question.id)!.standard_answer }}
                </div>
              </div>

              <!-- Score -->
              <div
                v-if="getEvaluation(question.id)!.total_score_included !== false"
                class="mb-2 text-center"
              >
                <span
                  class="text-2xl font-bold"
                  :class="
                    getEvaluation(question.id)!.score >= 7
                      ? 'text-green-600'
                      : getEvaluation(question.id)!.score >= 5
                        ? 'text-yellow-600'
                        : 'text-red-600'
                  "
                >
                  {{ getEvaluation(question.id)!.score }}
                </span>
                <span class="text-gray-400 text-lg"
                  >/{{ question.score ?? (question.type === 'fill_blank' ? 5 : 10) }}</span
                >
              </div>
              <div
                v-if="getEvaluation(question.id)!.total_score_included === false"
                class="text-center text-gray-400 text-sm mb-2"
              >
                （未启用AI评分，不计入总分）
              </div>

              <!-- Analysis -->
              <div
                v-if="getEvaluation(question.id)!.analysis"
                class="p-3 bg-purple-50 border border-purple-100 rounded-lg"
              >
                <div class="text-xs text-purple-600 font-medium mb-1">得分点 / 失分点分析</div>
                <div class="text-sm text-gray-700 whitespace-pre-wrap">
                  {{ getEvaluation(question.id)!.analysis }}
                </div>
              </div>
            </template>
            <div
              v-else
              class="p-3 bg-gray-50 border border-gray-200 rounded-lg text-center text-sm text-gray-500"
            >
              评分暂不可用，请查看参考答案自行评判
            </div>
          </div>
        </div>

        <!-- Explanation (for non fill_blank/short_answer, shown after submit) -->
        <div
          v-if="
            submitted &&
            question.type !== 'fill_blank' &&
            question.type !== 'short_answer' &&
            question.explanation
          "
          class="px-4 pb-4"
        >
          <div class="p-3 bg-purple-50 border border-purple-100 rounded-lg">
            <div class="text-xs text-purple-600 font-medium mb-1">解析</div>
            <p class="text-sm text-gray-700">{{ question.explanation }}</p>
          </div>
        </div>
      </div>
    </div>

    <!-- Footer: Submit button -->
    <div
      v-if="!submitted && questions.length > 0"
      class="bg-white border-t border-gray-200 px-4 py-3 flex-shrink-0"
    >
      <div class="mb-3 flex items-center gap-2">
        <input
          id="ai-grading-toggle"
          v-model="useAiGrading"
          type="checkbox"
          class="w-4 h-4 text-purple-600 rounded border-gray-300"
        />
        <label for="ai-grading-toggle" class="text-sm text-gray-600">
          启用AI评分（填空题和简答题将获得详细反馈）
        </label>
      </div>
      <button
        class="w-full py-2.5 rounded-lg font-medium text-white transition-colors flex items-center justify-center gap-2 bg-purple-600 hover:bg-purple-700"
        :disabled="isEvaluating"
        @click="submitQuiz"
      >
        <Loader2 v-if="isEvaluating" class="w-4 h-4 animate-spin" />
        {{ isEvaluating ? 'AI 评分中...' : '提交答案' }}
      </button>
    </div>
  </div>
</template>
