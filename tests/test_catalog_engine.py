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
    search:{}, tags:{py:{path:'indexes/tags/py.json'},cl:{path:'indexes/tags/cl.json'},ja:{path:'indexes/tags/ja.json'}},
    languages:{py:{path:'indexes/languages/py.json'}}, categories:{}, licenses:{},
  }},
  'https://raw.test/rev/data/catalog/direct/indexes/tags/py.json':{python:[[0,0],[0,1]]},
  'https://raw.test/rev/data/catalog/direct/indexes/tags/cl.json':{cli:[[0,0]]},
  'https://raw.test/rev/data/catalog/direct/indexes/tags/ja.json':{javascript:[[0,1]]},
  'https://raw.test/rev/data/catalog/direct/indexes/languages/py.json':{python:[[0,0]]},
  'https://raw.test/rev/data/catalog/direct/blocks/b000000.json':blocks,
};
global.document = {
  baseURI:'https://tpecka180.github.io/awesome-indie-projects/catalog.html',
  getElementById:(id)=>elements[id],
  createElement:()=>new Element(),
  createTextNode:(text)=>{const e=new Element();e.textContent=text;return e;},
};
global.fetch = async (url)=> {
  if (url.startsWith('https://tpecka180.github.io/awesome-indie-projects/data/catalog/direct/')) url=url.replace('https://tpecka180.github.io/awesome-indie-projects/data/catalog/direct/', 'https://raw.test/rev/data/catalog/direct/');
  const value=data[url];
  if (!value) throw new Error('Unexpected request: '+url);
  return {ok:true,headers:{get:()=>null},json:async()=>value,arrayBuffer:async()=>new TextEncoder().encode(JSON.stringify(value)).buffer};
};
vm.runInThisContext(fs.readFileSync(process.argv[1], 'utf8'));
const pause=()=>new Promise((resolve)=>setTimeout(resolve,300));
(async()=>{
  await pause();
  elements.language.value='P'; elements.language.dispatch('input'); await pause();
  assert(elements['language-options'].children.some((option)=>option.value==='python'), 'one-character language suggestions should appear');
  elements.language.value='Python'; elements.language.dispatch('input'); await pause();
  elements.topic.value='python cli'; elements['add-tag'].dispatch('click'); await pause();
  assert.equal(elements['selected-tags'].children.length, 2, 'space-separated tags should become two selectable chips');
  elements['match-mode'].checked=false; elements.catalogFilters.dispatch('submit'); await pause();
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


def test_catalog_index_contains_fielded_bm25f_and_ten_language_vocabulary(tmp_path):
    projects = [
        {
            "repository_id": 1, "name": "Screen Capture",
            "description": "A screen recorder for Linux",
            "category": "Multimedia", "github_topics": ["screen-recording"],
            "aip_tags": [], "languages": ["Rust"],
            "license": {"spdx_id": "MIT"},
        },
        {
            "repository_id": 2, "name": "Image Editor",
            "description": "Edit images", "category": "Design",
            "github_topics": ["image-editing"], "aip_tags": [],
            "languages": ["Python"], "license": {"spdx_id": "Apache-2.0"},
        },
    ]
    manifest = catalog_data_module.build_catalog_data(projects, tmp_path, generated_at="test")
    assert manifest["ranking"]["algorithm"] == "BM25F-v1"
    assert manifest["ranking"]["popularity_weight"] == 0
    assert len(manifest["ranking_segments"]) > 0
    descriptor = manifest["dictionary"]
    vocabulary = json.loads((tmp_path / "data/catalog/direct" / descriptor["path"]).read_text(encoding="utf-8"))
    assert len(vocabulary["languages"]) == 10
    assert len(vocabulary["concepts"]) >= 5
    assert descriptor["sha256"]


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is needed to exercise the browser client")
def test_browser_search_uses_cross_language_concepts_and_negative_terms(tmp_path):
    projects = [
        {
            "repository_id": 1, "name": "Living Planet",
            "description": "An experimental multi-agent AI civilization simulator",
            "category": "Artificial Intelligence", "github_topics": ["simulation"],
            "aip_tags": [], "languages": ["Python"], "license": {"spdx_id": "MIT"},
        },
        {
            "repository_id": 2, "name": "OBS Compress",
            "description": "A screen recorder that can compress files",
            "category": "Multimedia", "github_topics": ["screen-recording"],
            "aip_tags": [], "languages": ["C++"], "license": {"spdx_id": "GPL-2.0"},
        },
        {
            "repository_id": 3, "name": "Archive Tool",
            "description": "File compression utility to compress files",
            "category": "Developer Tools", "github_topics": ["compression"],
            "aip_tags": [], "languages": ["Rust"], "license": {"spdx_id": "MIT"},
        },
    ]
    catalog_data_module.build_catalog_data(projects, tmp_path, generated_at="test")
    harness = r"""
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
class Element {
  constructor(id=''){this.id=id;this.value='';this.checked=false;this.disabled=false;this.children=[];this.handlers={};this.attributes={};this.text='';}
  addEventListener(type,fn){(this.handlers[type]||=[]).push(fn);}
  dispatch(type,extra={}){for(const fn of this.handlers[type]||[])fn({type,preventDefault(){},...extra});}
  replaceChildren(...children){this.children=[...children];this.text='';}
  append(...children){this.children.push(...children);}
  appendChild(child){this.append(child);}
  setAttribute(name,value){this.attributes[name]=value;}
  set textContent(value){this.text=String(value);this.children=[];}
  get textContent(){return this.text+this.children.map(x=>x.textContent||'').join('');}
}
const ids=['search','topic','category','language','license','match-mode','search-status','page-status','previous-page','next-page','projects','catalogFilters','tag-options','language-options','license-options','selected-tags','add-tag'];
const elements=Object.fromEntries(ids.map(id=>[id,new Element(id)]));
global.document={baseURI:'https://tpecka180.github.io/awesome-indie-projects/',getElementById:id=>elements[id],createElement:()=>new Element(),createTextNode:text=>{const e=new Element();e.textContent=text;return e;}};
global.location={search:''};
global.fetch=async url=>{
  const base='https://tpecka180.github.io/awesome-indie-projects/data/catalog/direct/';
  if(!String(url).startsWith(base))throw new Error('unexpected off-origin request: '+url);
  const relative=String(url).slice(base.length);
  const payload=fs.readFileSync(path.join(process.argv[2],'data/catalog/direct',relative));
  const value=JSON.parse(payload.toString('utf8'));
  return {ok:true,headers:{get:name=>name.toLowerCase()==='content-length'?String(payload.length):null},json:async()=>value,arrayBuffer:async()=>payload.buffer.slice(payload.byteOffset,payload.byteOffset+payload.byteLength)};
};
global.addEventListener=()=>{};
vm.runInThisContext(fs.readFileSync(process.argv[1],'utf8'));
const pause=()=>new Promise(resolve=>setTimeout(resolve,250));
(async()=>{
  await pause();
  elements.search.value='симулятор мира';
  elements.catalogFilters.dispatch('submit');
  await pause();
  assert.equal(elements.projects.children[0].children[0].textContent,'Living Planet','Russian intent should find the English civilization-simulation profile');
  elements.search.value='file compression not OBS';
  elements.catalogFilters.dispatch('submit');
  await pause();
  assert(elements.projects.children.some(row=>row.textContent.includes('Archive Tool')),'positive concept match should remain');
  assert(!elements.projects.children.some(row=>row.textContent.includes('OBS Compress')),'negative project term should be excluded');
  process.stdout.write('cross-language concept and negative-query checks passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
"""
    completed = subprocess.run(
        [shutil.which("node") or "node", "-e", harness, str(ENGINE), str(tmp_path)],
        capture_output=True, text=True, timeout=15, check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "checks passed" in completed.stdout
