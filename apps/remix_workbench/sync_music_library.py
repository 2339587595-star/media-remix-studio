"""Import existing music and publicly offered official previews; no AI or paid calls."""
import concurrent.futures as futures
import hashlib,json,re,shutil,time,unicodedata
from pathlib import Path
from urllib.parse import urlencode,urlparse
from urllib.request import Request,urlopen
from config import ROOT,WORKSPACE,allowed_file
from media import probe
import storage as db

LIB=WORKSPACE/'work/music_library_20261015'
REPORT=WORKSPACE/'outputs/工作台音乐库_20261015'
ALBUM='https://music.apple.com/us/album/6815627808'
QUERIES=[
 ('爱殇','小时姑娘','二创·伤感',['悲情','遗憾','宿命']),
 ('茶汤','郁可唯','二创·伤感',['失落','等候','关系']),
 ('诀别书','邓垚','二创·伤感',['钢琴','离别','回忆']),
 ('雪落下的声音','陆虎','二创·伤感',['遗憾','古装','离别']),
 ('红颜旧','刘涛','二创·伤感',['古装','回忆','隐忍']),
 ('不染','毛不易','二创·伤感',['爱情','宿命','仙侠']),
 ('无羁','肖战 王一博','二创·伤感',['知己','古装','情义']),
 ('黑月光','张碧晨 毛不易','二创·伤感',['宿命','虐恋','爆发']),
 ('予君书','小时姑娘','二创·伤感',['古风','人物','遗憾']),
 ('若梦','周深','二创·伤感',['成长','命运','回忆']),
 ('大鱼','周深','二创·伤感',['唯美','离别','牵挂']),
 ('凉凉','杨宗纬 张碧晨','二创·伤感',['古装','爱情','宿命']),
 ('偏爱','张芸京','二创·伤感',['执念','仙侠','情绪']),
 ('杀破狼','JS','二创·气场卡点',['仙侠','爆发','群像']),
 ('光的方向','张碧晨','二创·气场卡点',['成长','逆袭','燃']),
 ('Victory','Two Steps From Hell','二创·气场卡点',['史诗','动作','群像']),
 ('Star Sky','Two Steps From Hell','二创·气场卡点',['史诗','力量','成长']),
 ('Empire of Angels','Thomas Bergersen','二创·气场卡点',['史诗','气场','命运']),
 ('Strength of a Thousand Men','Two Steps From Hell','二创·气场卡点',['鼓点','战斗','气场']),
 ('七剑战歌','川井宪次','二创·气场卡点',['武侠','动作','气场']),
 ('天地孤影任我行','陈勋奇','二创·气场卡点',['武侠','孤独','气场']),
 ('刃','尚雯婕','二创·气场卡点',['反击','爆发','成长']),
 ('Eutopia','','二创·气场卡点',['变装','气场','速切']),
 ('幻昼','Shirfine','二创·气场卡点',['情绪','抬头','人物']),
 ('如愿','王菲','二创·温柔亲情',['亲情','传承','成长']),
 ('这世界那么多人','莫文蔚','二创·温柔亲情',['温柔','陪伴','回忆']),
 ('起风了','买辣椒也用券','二创·温柔亲情',['成长','青春','回忆']),
 ('问花','周深','二创·温柔亲情',['唯美','古风','温柔']),
 ('吹梦到西洲','黄诗扶 妖扬','二创·温柔亲情',['古风','唯美','爱情']),
 ('琵琶语','林海','二创·温柔亲情',['古风','器乐','静谧']),
 ('故乡的原风景','宗次郎','二创·温柔亲情',['乡愁','器乐','回忆']),
 ('风居住的街道','矶村由纪子','二创·温柔亲情',['钢琴','温柔','回忆']),
 ('深深的我们','刘惜君','本剧OST·演唱',['兰香如故','爱情','温柔']),
 ('同道','李佳薇','本剧OST·演唱',['兰香如故','成长','情义']),
]

def request_json(url):
    with urlopen(Request(url,headers={'User-Agent':'RemixWorkbench/1.0'}),timeout=25) as response:return json.load(response)

def clean(text):
    variants=dict(zip('愛殤紅顏舊無羈書劍戰晝風語問殺訣別魚夢這麼萬雲願湯劉濤張陸鄧堯芸楊緯買券塵歸來滿籬畫時裏響','爱殇红颜旧无羁书剑战昼风语问杀诀别鱼梦这么万云愿汤刘涛张陆邓垚芸杨纬买券尘归来满篱画时里响'))
    return re.sub(r'[\s\W_]+','',unicodedata.normalize('NFKC',text).translate(str.maketrans(variants)).casefold())

ARTISTS={'小时姑娘':['Xiao Shi Gu Niang','HourGirl'],'明萌派':['Ming Meng Pai'],'邓垚':['垚垚老师','Deng Yao'],'陆虎':['Lu Hu'],'刘涛':['Liu Tao'],'毛不易':['Mao Bu Yi','Mao Buyi'],'肖战':['Xiao Zhan'],'王一博':['Wang Yibo'],'张碧晨':['Diamond Zhang'],'周深':['Zhou Shen'],'杨宗纬':['Aska Yang'],'张芸京':['Jing Chang'],'川井宪次':['Kenji Kawai'],'陈勋奇':['Frankie Chan'],'尚雯婕':['Laure Shang'],'王菲':['Faye Wong'],'莫文蔚':['Karen Mok'],'黄诗扶':['Huang Shifu'],'妖扬':['王敬轩','Yao Yang'],'林海':['Lin Hai'],'宗次郎':['Sojiro'],'矶村由纪子':['Yukiko Isomura'],'刘惜君':['Sara Liu'],'李佳薇':['Jess Lee']}
ARTISTS['董冬冬']=['Dongdong Dong']
ARTISTS['郁可唯']=['Yisa Yu','YisaYu']
TITLE_ALIASES={'故乡的原风景':['故郷の原風景'],'幻昼':['Illusionary Daytime'],'七剑战歌':["Seven Swords' Victory",'Seven Swords Victory'],'天地孤影任我行':['Ashes of Time'],'光的方向':['The Direction of Light']}

def display_artist(name):
    for chinese,aliases in ARTISTS.items():
        for alias in sorted(aliases,key=len,reverse=True):
            if alias.isascii():name=re.sub(re.escape(alias),chinese,name,flags=re.I)
    return name

def base_title(text):
    return re.split(r'[（(\[]',text)[0].strip()

def search(spec):
    title,artist,category,tags=spec
    url='https://itunes.apple.com/search?'+urlencode({'term':title+' '+artist,'entity':'song','country':'us','limit':12})
    cache=LIB/'metadata'/('search_'+hashlib.sha256((title+artist).encode()).hexdigest()[:12]+'.json')
    data=json.loads(cache.read_text(encoding='utf8')) if cache.exists() else request_json(url)
    if not cache.exists():cache.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
    candidates=[]
    for row in data.get('results',[]):
        name=row.get('trackName','')
        if clean(base_title(name)) not in [clean(t) for t in [title]+TITLE_ALIASES.get(title,[])] or not row.get('previewUrl'):continue
        if re.search(r'伴奏|翻唱|加速|减速|DJ|remix|instrumental|karaoke|cover|live',name,re.I):continue
        terms=[alias for term in artist.split() for alias in [term]+ARTISTS.get(term,[])]
        artist_text=clean(row.get('artistName',''))
        # Do not replace a requested recording with an unrelated cover just to fill the library.
        matches=sum(clean(term) in artist_text for term in terms)
        if artist and not matches:continue
        score=10+5*matches
        candidates.append((score,row))
    if not candidates:return {'missing':title,'query':url,'category':category}
    row=max(candidates,key=lambda v:v[0])[1]
    actual_title=title if clean(row['trackName'])==clean(title) else row['trackName']
    return {'title':actual_title,'artist':row['artistName'],'category':category,'tags':tags,'track':row,'source_url':row['trackViewUrl']}

def register(path,title,artist,category,tags,source_url,kind='官方试听',extra=None):
    artist=display_artist(artist)
    path=allowed_file(path);duration=probe(path)['duration']
    if duration<3:raise ValueError('音源过短')
    key=hashlib.sha256((str(path)+'|'+title).encode()).hexdigest()[:16];ident='music_'+key
    payload={'path':str(path),'duration':duration,'music':True,'music_library':True,'song_title':title,'artist':artist,
        'music_category':category,'tags':tags,'source_url':source_url,'source':kind,'sample_only':kind=='官方试听',**(extra or {})}
    db.register('audio',title+' · '+artist,payload,ident)
    db.execute('UPDATE assets SET name=?,payload=? WHERE id=?',(title+' · '+artist,db.dumps(payload),ident))
    return {'asset_id':ident,'title':title,'artist':artist,'category':category,'duration':round(duration,3),'source_type':kind,'source_url':source_url,'path':str(path)}

def download(item):
    row=item['track'];url=row['previewUrl'];host=urlparse(url).hostname or ''
    if urlparse(url).scheme!='https' or not (host.endswith('.apple.com') or host.endswith('.mzstatic.com')):raise ValueError('不是官方公开试听地址')
    file=LIB/'previews'/(str(row['trackId'])+'.m4a')
    if not file.exists():
        with urlopen(Request(url,headers={'User-Agent':'RemixWorkbench/1.0'}),timeout=45) as response:
            data=response.read(20*1024*1024+1)
        if not 1000<len(data)<=20*1024*1024:raise ValueError('试听文件大小无效')
        part=file.with_suffix('.part');part.write_bytes(data);part.replace(file)
    return register(file,item['title'],item['artist'],item['category'],item['tags'],item['source_url'],extra={'official_track_id':row['trackId'],'full_track_duration':row.get('trackTimeMillis',0)/1000})

def main():
    for path in (LIB/'metadata',LIB/'previews',LIB/'local',REPORT):path.mkdir(parents=True,exist_ok=True)
    results=[];missing=[];errors=[]
    previous=json.loads((REPORT/'音乐入库清单.json').read_text(encoding='utf8')) if (REPORT/'音乐入库清单.json').exists() else {}
    local_specs=[('07_周深_大梦归_歌曲试听.wav','大梦归','周深',['人生','成长','命运']),('02_郁可唯_一曲微茫.wav','一曲微茫','郁可唯',['成长','人物','微光']),('03_黄龄_如故.wav','如故','黄龄',['回忆','宿命','古风']),('06_谭松韵_花开满篱院.wav','花开满篱院','谭松韵',['亲情','家庭','温暖']),('08_王铮亮_我来书写我的名.wav','我来书写我的名','王铮亮',['成长','逆袭','力量']),('09_张紫宁_入画.wav','入画','张紫宁',['爱情','温柔','古风'])]
    provenance=Path('C:/Users/39516/Documents/Codex/2026-10-07/github-github-github/outputs/兰香如故OST试听/来源与校验.json')
    sources=json.loads(provenance.read_text(encoding='utf8')).get('songs',[]) if provenance.exists() else []
    for filename,title,artist,tags in local_specs:
        path=WORKSPACE/'work/music'/filename
        source=next((r['page'] for r in sources if title in r.get('key','') and ('歌曲试听' not in filename or '歌曲试听' in r.get('key',''))),ALBUM)
        if path.exists():results.append(register(path,title,artist,'本剧OST·演唱',tags,source,'本地音源'))
    print(json.dumps({'local_ost':len(results)},ensure_ascii=False),flush=True)
    existing=json.loads((WORKSPACE/'outputs/兰香主母之路_素材收集_20261014/素材定位与节选.json').read_text(encoding='utf8'))
    for candidate in existing['music_candidates']:
        path=Path(candidate['source_file'])
        if path.is_file():results.append(register(path,candidate['title'],candidate['artist'],'二创·气场卡点',['卡点','人物','气场'],candidate['source_page'],'官方试听' if candidate['title']=='Eutopia' else '本地音源',{'recording_note':candidate['recording_note']}))
    tea=WORKSPACE/'work/用户参考/BGM核对/音乐原文件/C25_郁可唯_茶汤/BV1f54y1B7hh.m4a'
    if tea.is_file():results.append(register(tea,'茶汤','郁可唯','二创·伤感',['古风','遗憾','温柔','等待'],'https://www.bilibili.com/video/BV1f54y1B7hh/','本地音源',{'official_song_url':'https://music.apple.com/us/song/1762364723','recording_note':'复用此前C25配乐定位时收集的歌曲音源，不标作无损母带。'}))
    album_cache=LIB/'metadata/兰香如故_官方原声带.json'
    album=json.loads(album_cache.read_text(encoding='utf8')) if album_cache.exists() else request_json('https://itunes.apple.com/lookup?id=6815627808&entity=song&country=us')
    (LIB/'metadata/兰香如故_官方原声带.json').write_text(json.dumps(album,ensure_ascii=False,indent=2),encoding='utf8')
    local_titles={r['title'] for r in results};downloads=[]
    for row in album.get('results',[]):
        if row.get('wrapperType')!='track' or not row.get('previewUrl'):continue
        title=row['trackName'];base=base_title(title);instrumental='伴奏' in title
        if base in local_titles and not instrumental:continue
        category='本剧OST·伴奏' if instrumental else '本剧OST·配乐'
        downloads.append({'title':title,'artist':row['artistName'],'category':category,'tags':['兰香如故','古装','器乐' if not instrumental else '伴奏'],'track':row,'source_url':row['trackViewUrl']})
    # Exact original recording; retain its identity rather than substituting a cover.
    exact_cache=LIB/'metadata/偏爱_原唱定位.json'
    exact=json.loads(exact_cache.read_text(encoding='utf8')) if exact_cache.exists() else request_json('https://itunes.apple.com/lookup?id=905212063&country=us')
    if not exact_cache.exists():exact_cache.write_text(json.dumps(exact,ensure_ascii=False,indent=2),encoding='utf8')
    original=next((r for r in exact.get('results',[]) if r.get('trackId')==905212063 and r.get('previewUrl')),None)
    if original:
        downloads.append({'title':'偏爱','artist':original['artistName'],'category':'二创·伤感','tags':['执念','仙侠','爱情'],'track':original,'source_url':original['trackViewUrl']})
        local_titles.add('偏爱')
    # Parallel metadata searches with cached results and no AI classification.
    with futures.ThreadPoolExecutor(max_workers=4) as pool:
        pending={pool.submit(search,spec):spec[0] for spec in QUERIES if spec[0] not in local_titles}
        for done in futures.as_completed(pending):
            try:
                row=done.result()
                (missing if row.get('missing') else downloads).append(row)
            except Exception as ex:errors.append({'title':pending[done],'stage':'search','error':str(ex)[:200]})
    print(json.dumps({'official_previews_to_import':len(downloads),'not_found':len(missing)},ensure_ascii=False),flush=True)
    seen=set();downloads=[r for r in downloads if r['track']['trackId'] not in seen and not seen.add(r['track']['trackId'])]
    with futures.ThreadPoolExecutor(max_workers=5) as pool:
        pending={pool.submit(download,row):row['title'] for row in downloads}
        for done in futures.as_completed(pending):
            try:results.append(done.result())
            except Exception as ex:errors.append({'title':pending[done],'stage':'preview','error':str(ex)[:200]})
    # Keep accepted exact source excerpts as separate versions, without changing prior projects.
    for ident,category,tags in [('asset_bca6a897da8b4798','已用乐段',['爱殇','遗憾']),('asset_6e27248c27ea4d67','已用乐段',['忧郁幻昼','气场','卡点'])]:
        asset=db.asset(ident);asset['payload'].update(music_category=category,tags=tags,music_library=True,source='已有剪辑乐段')
        db.execute('UPDATE assets SET payload=? WHERE id=?',(db.dumps(asset['payload']),ident))
    receipt={'created':db.now(),'added':len(results),'tracks':sorted(results,key=lambda r:(r['category'],r['title'])),'missing':missing,'errors':errors,'listened':False,'note':'保留已用音乐与所有作品；官方试听是局部片段，不冒充完整版或原曲开头。标签是选曲提示，不是热门榜单排名。'}
    (REPORT/'音乐入库清单.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf8')
    categories={c:sum(r['category']==c for r in results) for c in sorted({r['category'] for r in results})}
    retained={r['asset_id'] for r in results}
    for old in previous.get('tracks',[]):
        if old['asset_id'] not in retained:
            asset=db.asset(old['asset_id']);asset['payload'].update(music=False,music_library=False,library_note='不以其他演唱版本代替指定版本；文件和历史引用保留')
            db.execute('UPDATE assets SET payload=? WHERE id=?',(db.dumps(asset['payload']),old['asset_id']))
    print(json.dumps({'added':len(results),'categories':categories,'missing':[r['missing'] for r in missing],'errors':errors},ensure_ascii=False),flush=True)

if __name__=='__main__':main()
