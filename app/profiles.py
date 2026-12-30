"""Named connections. Missing/default references retain legacy settings."""
import re
import copy

SERVICES=('webdav','github','cloudflare')

def get(cfg, service, ident='default'):
    import main as core
    ident=ident or 'default'
    if service=='webdav' and ident in cfg.get('_webdav_aliases',{}):
        return cfg['_webdav_aliases'][ident]
    if ident=='default': return cfg.get(service,{})
    item=cfg.get('profiles',{}).get(service,{}).get(ident)
    if not isinstance(item,dict): raise core.SyncError(f'{service} 连接组不存在：{ident}')
    return item

def attach_webdav_aliases(cfg,items):
    import main as core
    import server_storage as servers
    import json
    aliases={}
    for profile,(ident,c) in servers.webdav_aliases(items).items():
        old=cfg.get('webdav',{}) if profile=='default' else cfg.get('profiles',{}).get('webdav',{}).get(profile,{})
        signature=core.digest(json.dumps([c.get(k,'') for k in ('protocol','host','port','username','root','share')],ensure_ascii=False).encode())
        result={'label':c['label'],'url':'server://'+ident+'/'+signature,'timeout':c['timeout'],'verify_ssl':True,
                'max_download_gb':old.get('max_download_gb',5),'_server_id':ident,'_server_protocol':c['protocol']}
        core.normalize_webdav_limit(result);aliases[profile]=result
    cfg['_webdav_aliases']=aliases


def webdav_path(settings,path):
    import main as core
    if settings.get('_server_id'):
        import server_storage
        return server_storage.webdav_path(path)
    return core.source_url(settings['url'],path)


def scoped(cfg, task):
    result=dict(cfg)
    for service in SERVICES:
        result[service]=get(cfg,service,task.get(service+'_profile','default'))
    return result

def entries(cfg):
    for service, groups in cfg.get('profiles',{}).items():
        for ident,settings in groups.items(): yield service,ident,settings

def validate(cfg):
    import main as core
    p=cfg.get('profiles',{})
    if not isinstance(p,dict) or set(p)-set(SERVICES): raise core.SyncError('连接组配置无效')
    for service,groups in p.items():
        if not isinstance(groups,dict) or len(groups)>50: raise core.SyncError('每类最多50个附加连接组')
        for ident,s in groups.items():
            if ident=='default' or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',ident) or not isinstance(s,dict): raise core.SyncError('连接组标识无效')
            if not isinstance(s.get('label',''),str): raise core.SyncError('连接组名称无效')
            for key in {'webdav':('username','password'),'github':('token',),'cloudflare':('account_id','token')}[service]:
                s.setdefault(key,'')  # never silently use the default group's credentials
            s.setdefault('timeout',30)
            if type(s['timeout']) not in (int,float) or not 0<s['timeout']<=300: raise core.SyncError('连接组超时无效')
            if service=='webdav':
                s.setdefault('verify_ssl',True);core.normalize_webdav_limit(s)
                if type(s['verify_ssl']) is not bool: raise core.SyncError('WebDAV 连接组参数无效')
                if s.get('url'): core.source_url(s['url'],'probe')
            elif service=='github':
                s.setdefault('branch','main');s.setdefault('max_file_bytes',1000000);core.validate_github_proxy(s)
                core.github_file_limit(s)
            else:
                import dns_sync
                dns_sync.zones_config(s)
                dns_sync.validate_link_naming(s.get('link_naming'))

def secret_section(cfg, section):
    service,sep,ident=section.partition(':')
    if sep: return cfg.get('profiles',{}).get(service,{}).get(ident,{})
    return cfg.get(service,{})
