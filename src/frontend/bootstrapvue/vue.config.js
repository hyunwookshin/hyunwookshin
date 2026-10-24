const HtmlWebpackPlugin = require('html-webpack-plugin')
const pages = require('./src/pages.json')

const SITE_URL = 'https://www.hyunwookshin.com'

function escapeHtml(s) {
  return String(s)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
}

// Per-page values read by public/index.html, so every route ships with its own
// <title>, description and canonical URL in the static HTML that crawlers fetch.
function pageOptions(page) {
  return {
    pageTitle: escapeHtml(page.title),
    pageDescription: escapeHtml(page.description),
    pageHeading: escapeHtml(page.heading),
    canonicalUrl: SITE_URL + page.path,
    navPages: pages.map(p => ({ path: p.path, nav: escapeHtml(p.nav) }))
  }
}

module.exports = {
  chainWebpack: config => {
    const [baseOptions] = config.plugin('html').get('args')

    pages.forEach(page => {
      if (page.path === '/') {
        config.plugin('html').tap(([opts]) => [Object.assign({}, opts, pageOptions(page))])
      } else {
        // e.g. /serverless/ -> serverless/index.html, which the S3 website
        // endpoint serves for both /serverless and /serverless/
        config.plugin('html-' + page.name).use(HtmlWebpackPlugin, [
          Object.assign({}, baseOptions, pageOptions(page), {
            filename: page.path.slice(1) + 'index.html'
          })
        ])
      }
    })
  }
}
