<template>
  <div id="app" class="site" :class="'season-' + backdrop.season">

    <header class="nav">
      <div class="container nav__inner">
        <router-link to="/" class="brand">hyunwook shin</router-link>
        <nav class="nav__links" aria-label="Sections">
          <router-link
            v-for="p in pages"
            :key="p.name"
            :to="p.path"
            :exact="p.path === '/'"
            class="nav__link">{{ p.nav }}</router-link>
        </nav>
        <div class="nav__social">
          <a href="https://github.com/hyunwookshin" class="icon-btn" aria-label="GitHub" title="GitHub">
            <svg viewBox="0 0 16 16" width="18" height="18" aria-hidden="true"><path fill="currentColor" d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8z"/></svg>
          </a>
          <a href="https://www.linkedin.com/in/hwshin/" class="icon-btn" aria-label="LinkedIn" title="LinkedIn">
            <svg viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"><path fill="currentColor" d="M20.447 20.452h-3.554v-5.569c0-1.328-.027-3.037-1.852-3.037-1.853 0-2.136 1.445-2.136 2.939v5.667H9.351V9h3.414v1.561h.046c.477-.9 1.637-1.85 3.37-1.85 3.601 0 4.267 2.37 4.267 5.455v6.286zM5.337 7.433a2.062 2.062 0 01-2.063-2.065 2.064 2.064 0 112.063 2.065zm1.782 13.019H3.555V9h3.564v11.452zM22.225 0H1.771C.792 0 0 .774 0 1.729v20.542C0 23.227.792 24 1.771 24h20.451C23.2 24 24 23.227 24 22.271V1.729C24 .774 23.2 0 22.222 0h.003z"/></svg>
          </a>
        </div>
      </div>
    </header>

    <section class="hero">
      <div
        class="hero__backdrop"
        :class="{ 'is-loaded': backdropLoaded }"
        :style="{ backgroundImage: 'url(' + backdrop.src + ')' }"></div>
      <div v-if="page" class="container hero__inner">
        <h1 class="hero__title">{{ page.heading }}</h1>
        <p class="hero__intro">{{ page.intro }}</p>
        <a v-if="page.link" :href="page.link.href" class="hero__link">
          {{ page.link.label }} <span aria-hidden="true">&rarr;</span>
        </a>
      </div>
      <a
        :href="'https://beautifulhash.com/#' + backdrop.hash"
        class="hero__credit"
        aria-label="See this landscape on BeautifulHash"
        title="See this landscape on BeautifulHash">
        <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/></svg>
      </a>
    </section>

    <main class="container main">
      <router-view :key="$route.path"/>
    </main>

    <footer class="footer">
      <div class="container footer__inner">
        <p class="footer__copy">Hyunwook Shin &copy; {{ year }}</p>
        <nav class="footer__links" aria-label="Footer">
          <router-link v-for="p in pages" :key="p.name" :to="p.path">{{ p.nav }}</router-link>
        </nav>
      </div>
    </footer>

  </div>
</template>

<script>
import pages from './pages.json'
import backdrops from './backdrops.json'

// Northern-hemisphere seasons by month (0 = January).
const SEASON_BY_MONTH = [
  'winter', 'winter', 'spring', 'spring', 'spring', 'summer',
  'summer', 'summer', 'fall', 'fall', 'fall', 'winter'
]

// Today, or the date in ?date=YYYY-MM-DD for previewing another season.
function currentDate() {
  const param = new URLSearchParams(window.location.search).get('date')
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(param || '')
  if (m) {
    const d = new Date(+m[1], m[2] - 1, +m[3])
    if (d.getMonth() === m[2] - 1 && d.getDate() === +m[3]) {
      return d
    }
  }
  return new Date()
}

// A random BeautifulHash landscape from the current season, rendered ahead of
// time by scripts/backdrops.sh.
function pickBackdrop() {
  const season = SEASON_BY_MONTH[currentDate().getMonth()]
  const hashes = backdrops[season]
  const i = Math.floor(Math.random() * hashes.length)
  return {
    src: process.env.BASE_URL + 'backdrops/' + season + '/' + String(i).padStart(2, '0') + '.webp',
    hash: hashes[i],
    season
  }
}

export default {
  name: 'app',
  data() {
    return {
      pages,
      year: new Date().getFullYear(),
      backdrop: pickBackdrop(),
      backdropLoaded: false
    }
  },
  mounted() {
    // Fade the landscape in once it has loaded rather than painting it in strips.
    const img = new Image()
    img.onload = () => { this.backdropLoaded = true }
    img.src = this.backdrop.src
  },
  computed: {
    page() {
      return this.$route.meta.page
    }
  }
}
</script>

<style>
:root {
  --ink: #0b1020;
  --text: #0f172a;
  --text-muted: #475569;
  --text-subtle: #64748b;
  --line: #e2e8f0;
  --bg: #f6f7fb;
  --surface: #ffffff;
  --accent: #6d5dfc;
  --accent-soft: #eeecff;
  --accent-2: #22d3ee;
  --radius: 16px;
  --shadow-sm: 0 1px 2px rgba(15, 23, 42, 0.04), 0 1px 3px rgba(15, 23, 42, 0.06);
  --shadow-lg: 0 12px 32px -8px rgba(15, 23, 42, 0.18), 0 4px 10px -4px rgba(15, 23, 42, 0.08);
  --font: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;
}

/* Accents follow the season of the hero landscape. Each --accent keeps at
   least 4.5:1 contrast on white and on its --accent-soft. */
.season-winter {
  --accent: #3a6ea5;
  --accent-soft: #e7eff8;
  --accent-2: #a9c8e8;
}
.season-spring {
  --accent: #437a28;
  --accent-soft: #ecf5e4;
  --accent-2: #c9d94a;
}
.season-summer {
  --accent: #1f7a5c;
  --accent-soft: #e2f3ec;
  --accent-2: #6cc39a;
}
.season-fall {
  --accent: #b5500f;
  --accent-soft: #fcebdd;
  --accent-2: #f0b232;
}

* {
  box-sizing: border-box;
}

body {
  background-color: var(--bg) !important;
  font-family: var(--font) !important;
  color: var(--text) !important;
  -webkit-font-smoothing: antialiased;
  -moz-osx-font-smoothing: grayscale;
}

a,
a:hover {
  text-decoration: none;
}

.container {
  max-width: 1120px;
  margin: 0 auto;
  padding: 0 24px;
}

.site {
  min-height: 100vh;
  display: flex;
  flex-direction: column;
}

/* ── Header ─────────────────────────────────────────── */
.nav {
  position: sticky;
  top: 0;
  z-index: 100;
  background-color: rgba(11, 16, 32, 0.82);
  -webkit-backdrop-filter: saturate(160%) blur(14px);
  backdrop-filter: saturate(160%) blur(14px);
  border-bottom: 1px solid rgba(255, 255, 255, 0.06);
}
.nav__inner {
  display: flex;
  align-items: center;
  gap: 24px;
  height: 64px;
}
.brand {
  font-family: 'Montserrat', "Calibri Light", Arial, sans-serif;
  font-size: 1.3rem;
  font-weight: 300;
  letter-spacing: 0.01em;
  color: #fff !important;
  white-space: nowrap;
}
.nav__links {
  display: flex;
  gap: 4px;
  margin-left: auto;
}
.nav__link {
  padding: 7px 14px;
  border-radius: 999px;
  font-size: 0.9rem;
  font-weight: 500;
  color: rgba(255, 255, 255, 0.68) !important;
  white-space: nowrap;
  transition: color 0.15s, background-color 0.15s;
}
.nav__link:hover {
  color: #fff !important;
  background-color: rgba(255, 255, 255, 0.06);
}
.nav__link.router-link-active {
  color: #fff !important;
  background-color: rgba(255, 255, 255, 0.12);
}
.nav__social {
  display: flex;
  gap: 4px;
  padding-left: 16px;
  border-left: 1px solid rgba(255, 255, 255, 0.12);
}
.icon-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  border-radius: 999px;
  color: rgba(255, 255, 255, 0.68) !important;
  transition: color 0.15s, background-color 0.15s;
}
.icon-btn:hover {
  color: #fff !important;
  background-color: rgba(255, 255, 255, 0.08);
}

/* ── Hero ───────────────────────────────────────────── */
.hero {
  position: relative;
  overflow: hidden;
  background-color: var(--ink);
  color: #fff;
  margin-top: -64px;
  padding: 136px 0 104px;
}
.hero__backdrop,
.hero::after {
  position: absolute;
  top: 0;
  right: 0;
  bottom: 0;
  left: 0;
  pointer-events: none;
}
.hero__backdrop {
  background-position: center 78%;
  background-size: cover;
  background-repeat: no-repeat;
  opacity: 0;
  transition: opacity 0.8s ease;
}
.hero__backdrop.is-loaded {
  opacity: 1;
}
/* Darkens the landscape behind the text so the heading stays readable. */
.hero::after {
  content: '';
  background:
    linear-gradient(90deg, rgba(11, 16, 32, 0.78) 0%, rgba(11, 16, 32, 0.52) 55%, rgba(11, 16, 32, 0.22) 100%),
    linear-gradient(180deg, rgba(11, 16, 32, 0.35) 0%, transparent 40%);
}
.hero__inner {
  position: relative;
  z-index: 1;
}
/* A frosted-glass button linking to this landscape on beautifulhash.com. */
.hero__credit {
  position: absolute;
  right: 24px;
  bottom: 64px;
  z-index: 1;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 38px;
  height: 38px;
  border-radius: 999px;
  color: rgba(255, 255, 255, 0.85) !important;
  background: linear-gradient(135deg, rgba(255, 255, 255, 0.22), rgba(255, 255, 255, 0.06));
  border: 1px solid rgba(255, 255, 255, 0.28);
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.35),
    inset 0 -1px 0 rgba(255, 255, 255, 0.06),
    0 6px 18px rgba(0, 0, 0, 0.18);
  -webkit-backdrop-filter: blur(12px) saturate(170%);
  backdrop-filter: blur(12px) saturate(170%);
  transition: color 0.15s, background 0.15s, transform 0.15s;
}
.hero__credit:hover {
  color: #fff !important;
  background: linear-gradient(135deg, rgba(255, 255, 255, 0.32), rgba(255, 255, 255, 0.1));
  transform: translateY(-1px);
}
.hero__title {
  margin: 0 0 16px;
  font-size: 3rem;
  font-weight: 700;
  letter-spacing: -0.025em;
  line-height: 1.1;
  color: #fff;
}
.hero__intro {
  max-width: 640px;
  margin: 0;
  font-size: 1.05rem;
  line-height: 1.7;
  color: rgba(255, 255, 255, 0.72);
}
.hero__link {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin-top: 24px;
  padding: 9px 18px;
  border-radius: 999px;
  font-size: 0.9rem;
  font-weight: 600;
  color: var(--ink) !important;
  background-color: #fff;
  transition: transform 0.15s, box-shadow 0.15s;
}
.hero__link:hover {
  transform: translateY(-1px);
  box-shadow: 0 6px 20px rgba(0, 0, 0, 0.35);
}

/* ── Main ───────────────────────────────────────────── */
.main {
  position: relative;
  z-index: 1;
  flex: 1;
  width: 100%;
  margin-top: -48px;
  padding-bottom: 72px;
}

/* ── Footer ─────────────────────────────────────────── */
.footer {
  border-top: 1px solid var(--line);
  background-color: var(--surface);
}
.footer__inner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
  padding-top: 28px;
  padding-bottom: 28px;
}
.footer__copy {
  margin: 0;
  font-size: 0.85rem;
  color: var(--text-subtle);
}
.footer__links {
  display: flex;
  flex-wrap: wrap;
  gap: 20px;
}
.footer__links a {
  font-size: 0.85rem;
  color: var(--text-muted) !important;
}
.footer__links a:hover {
  color: var(--accent) !important;
}

/* ── Responsive ─────────────────────────────────────── */
@media (max-width: 760px) {
  .container {
    padding: 0 16px;
  }
  .nav__inner {
    flex-wrap: wrap;
    height: auto;
    gap: 0;
    padding-top: 12px;
  }
  .nav__social {
    margin-left: auto;
    padding-left: 0;
    border-left: none;
  }
  /* An even grid of section links instead of a scrolling row, so none are
     hidden off-screen. */
  .nav__links {
    order: 3;
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    width: 100%;
    margin: 8px 0 0;
    padding-bottom: 10px;
    gap: 2px;
  }
  .nav__link {
    padding: 6px 4px;
    font-size: 0.85rem;
    text-align: center;
  }
  .hero {
    margin-top: 0;
    padding: 36px 0 108px;
  }
  /* Sits in the gap between the hero text and the cards. */
  .hero__credit {
    right: 16px;
    bottom: 60px;
    width: 34px;
    height: 34px;
  }
  .footer__inner {
    flex-direction: column;
    text-align: center;
  }
  .footer__links {
    justify-content: center;
    gap: 8px 18px;
  }
  .hero__title {
    font-size: 2.1rem;
  }
  .hero__intro {
    font-size: 0.98rem;
  }
}
</style>
