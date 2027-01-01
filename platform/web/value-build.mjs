// Build a portable demo from synthetic data only, without the login client.
import {readFileSync,writeFileSync} from 'node:fs'
import {build} from 'vite'
import vue from '@vitejs/plugin-vue'
const {output}=await build({
  configFile:false,plugins:[vue(),{
    name:'demo-entry',
    resolveId(id){if(id==='virtual:value')return id},
    load(id){
      if(id==='virtual:value')return `
        import {createApp} from 'vue'
        import Demo from '/ValueDemo.vue'
        createApp(Demo).mount('#app')
      `
    }
  }],
  build:{cssCodeSplit:false,write:false,rollupOptions:{input:'virtual:value',output:{format:'iife'}}}
})
const js=output.find(x=>x.type==='chunk').code
const css=output.find(x=>x.fileName.endsWith('.css')).source
const base=readFileSync('Console.vue','utf8').split('<style>')[1].split('</style>')[0]
const license=readFileSync('node_modules/vue/LICENSE','utf8')
writeFileSync(process.argv[2]||'value.html',`<!doctype html><html lang="zh-CN"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>企业 AI 任务平台 · V11.1</title><style>${base}\n${css}</style></head>
<body><div id="app"></div><!-- Vue license\n${license} --><script>${js.replaceAll('</script','<\\/script')}</script></body></html>`)
