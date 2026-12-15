import { createRouter, createWebHistory } from 'vue-router'
import DiaryView from '../views/DiaryView.vue'
import HistoryView from '../views/HistoryView.vue'
import CharacterView from '../views/CharacterView.vue'
import CharacterStudio from '../views/CharacterStudio.vue'
import MoodView from '../views/MoodView.vue'
import LettersView from '../views/LettersView.vue'
import ModelView from '../views/ModelView.vue'
import ScrapbookView from '../views/ScrapbookView.vue'

export default createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', redirect: '/diary' },
    { path: '/diary/:date?', name: 'diary', component: DiaryView },
    { path: '/scrapbook/:date?', name: 'scrapbook', component: ScrapbookView },
    { path: '/history', name: 'history', component: HistoryView },
    { path: '/mood', name: 'mood', component: MoodView },
    { path: '/letters', name: 'letters', component: LettersView },
    { path: '/models', name: 'models', component: ModelView },
    { path: '/characters', name: 'characters', component: CharacterView },
    { path: '/studio', name: 'studio', component: CharacterStudio },
  ],
})
