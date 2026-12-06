"""Smoke-test the static catalog client with deterministic browser and data mocks."""
from __future__ import annotations

import importlib.util
import shutil
import json
import subprocess
from pathlib import Path

import pytest

ENGINE = Path(__file__).parents[1] / "site" / "catalog_engine.js"
CATALOG_DATA = Path(__file__).parents[1] / "site" / "catalog_data.py"
catalog_data_spec = importlib.util.spec_from_file_location("aip_catalog_data", CATALOG_DATA)
catalog_data_module = importlib.util.module_from_spec(catalog_data_spec)
catalog_data_spec.loader.exec_module(catalog_data_module)


def test_catalog_indexes_ten_thousand_topics_and_new_topics(tmp_path):
    projects = []
    for project_index in range(500):
        topics = [f"topic-{project_index * 20 + offset:05d}" for offset in range(20)]
        if project_index == 0:
            topics.append("brand-new-topic")
        projects.append({
            "repository_id": project_index + 1,
            "name": f"Project {project_index}",
            "url": f"https://github.com/example/project-{project_index}",
            "category": "Developer Tools",
            "github_topics": topics,
            "aip_tags": [],
            "languages": [],
            "license": {"spdx_id": "MIT"},
        })

    manifest = catalog_data_module.build_catalog_data(projects, tmp_path, generated_at="test")
    all_topics = {}
    for descriptor in manifest["segments"]["tags"].values():
        all_topics.update(json.loads((tmp_path / "data/catalog/direct" / descriptor["path"]).read_text()))

    assert len(all_topics) == 10_001
    assert "topic-09999" in all_topics
    assert "brand-new-topic" in all_topics


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is needed to exercise the browser client")
def test_catalog_client_suggests_languages_and_keeps_multiple_tags():
    harness = r"""
const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
class Element {
  constructor(id='') { this.id=id; this.value=''; this.checked=false; this.disabled=false; this.children=[]; this.handlers={}; this.attributes={}; this.text=''; }
  addEventListener(type, fn) { (this.handlers[type] ||= []).push(fn); }
  dispatch(type, extra={}) { for (const fn of this.handlers[type] || []) fn({type, preventDefault(){}, ...extra}); }
  replaceChildren(...children) { this.children=[...children]; this.text=''; }
  append(...children) { this.children.push(...children); }
  appendChild(child) { this.append(child); }
  setAttribute(name, value) { this.attributes[name]=value; }
  set textContent(value) { this.text=String(value); this.children=[]; }
  get textContent() { return this.text + this.children.map((x)=>x.textContent || '').join(''); }
}
const ids = ['search','topic','category','language','license','match-mode','search-status','page-status','previous-page','next-page','projects','catalogFilters','tag-options','language-options','license-options','selected-tags','add-tag'];
const elements = Object.fromEntries(ids.map((id)=>[id,new Element(id)]));
const blocks = {projects:[
  {repository_id:1,name:'Python CLI',description:'python cli project',category:'Tools',github_topics:['python','cli'],aip_tags:[],languages:['Python'],license:{spdx_id:'MIT'}},
  {repository_id:2,name:'JavaScript UI',description:'javascript interface',category:'Tools',github_topics:['python','javascript'],aip_tags:[],languages:['JavaScript'],license:{spdx_id:'MIT'}},
]};
const data = {
  'https://raw.test/rev/data/catalog/direct/manifest.json': {schema_version:1,count:2,block_size:100,block_count:1,segments:{
    search:{py:{path:'indexes/search/py.json'}}, tags:{py:{path:'indexes/tags/py.json'},cl:{path:'indexes/tags/cl.json'},ja:{path:'indexes/tags/ja.json'}},
    languages:{py:{path:'indexes/languages/py.json'}}, categories:{}, licenses:{},
  }},
  'https://raw.test/rev/data/catalog/direct/indexes/search/py.json':{python:[[0,0],[0,1]]},
  'https://raw.test/rev/data/catalog/direct/indexes/tags/py.json':{python:[[0,0],[0,1]]},
  'https://raw.test/rev/data/catalog/direct/indexes/tags/cl.json':{cli:[[0,0]]},
  'https://raw.test/rev/data/catalog/direct/indexes/tags/ja.json':{javascript:[[0,1]]},
  'https://raw.test/rev/data/catalog/direct/indexes/languages/py.json':{python:[[0,0]]},
  'https://raw.test/rev/data/catalog/direct/blocks/b000000.json':blocks,
};
global.document = {
  getElementById:(id)=>elements[id],
  createElement:()=>new Element(),
  createTextNode:(text)=>{const e=new Element();e.textContent=text;return e;},
};
global.window = {
  location:{search:'?q=python',href:'https://tpecka180.github.io/awesome-indie-projects/catalog.html?q=python'},
  history:{replaceState(_state,_title,url){this.lastUrl=String(url);}},
};
global.fetch = async (url)=> {
  if (url === 'catalog-pointer.json') return {ok:true,headers:{get:()=>null},json:async()=>({revision:'a'.repeat(40)})};
  if (url.startsWith('https://raw.githubusercontent.com/')) url=url.replace('https://raw.githubusercontent.com/TPECKA180/awesome-indie-projects/'+'a'.repeat(40), 'https://raw.test/rev');
  const value=data[url];
  if (!value) throw new Error('Unexpected request: '+url);
  return {ok:true,headers:{get:()=>null},json:async()=>value};
};
vm.runInThisContext(fs.readFileSync(process.argv[1], 'utf8'));
const pause=()=>new Promise((resolve)=>setTimeout(resolve,300));
(async()=>{
  await pause();
  assert.equal(elements.search.value, 'python', 'SearchAction q parameter should preload the catalog query');
  elements.language.value='P'; elements.language.dispatch('input'); await pause();
  assert(elements['language-options'].children.some((option)=>option.value==='python'), 'one-character language suggestions should appear');
  elements.language.value='Python'; elements.language.dispatch('input'); await pause();
  elements.topic.value='python cli'; elements['add-tag'].dispatch('click'); await pause();
  assert.equal(elements['selected-tags'].children.length, 2, 'space-separated tags should become two selectable chips');
  elements['match-mode'].checked=false; elements.catalogFilters.dispatch('submit'); await pause();
  assert(window.history.lastUrl.includes('q=python'), 'query parameter should remain shareable after search');
  assert(elements.projects.children.some((row)=>row.textContent.includes('Python CLI')), 'AND should keep the project matching both tags');
  assert(!elements.projects.children.some((row)=>row.textContent.includes('JavaScript UI')), 'AND should exclude projects missing either tag');
  process.stdout.write('language suggestions and multiple-tag AND search passed');
})().catch((error)=>{console.error(error);process.exitCode=1;});
"""
    completed = subprocess.run(
        [shutil.which("node") or "node", "-e", harness, str(ENGINE)],
        capture_output=True, text=True, timeout=15, check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "passed" in completed.stdout
