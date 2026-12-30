using System.Diagnostics;
using System.Net.Http;
using System.Security.Cryptography;
using System.Text.Json;
using Microsoft.Win32;

// Local WPS opens a private copy; only the scoped server capability can write it back.
// Never accept a local executable, filename path or upload destination from page messages.
sealed class WpsDocuments : IDisposable {
    const long MaxBytes=256L*1024*1024;
    readonly Form owner;
    readonly string cacheRoot;
    readonly Action<string,bool> notify;
    readonly HttpClient http=new(new HttpClientHandler{AllowAutoRedirect=false,UseCookies=false}){Timeout=TimeSpan.FromMinutes(3)};
    readonly System.Windows.Forms.Timer timer=new(){Interval=1800};
    readonly ToolStripMenuItem menu=new("本地 WPS 文档");
    readonly Dictionary<string,Entry> sessions=new(StringComparer.Ordinal);
    bool ticking,disposed;
    record struct Stamp(long Length,long Ticks);
    sealed class Entry {
        public required string Origin,Token,Name,Path,Exe,Hash;
        public bool Editable,Busy;
        public Stamp Sent,Seen;
        public Stamp? Failed;
        public DateTime SeenAt,LastToast;
        public string Status="等待 WPS 保存";
    }
    public WpsDocuments(Form owner,string data,Action<string,bool> notify){
        this.owner=owner;this.notify=notify;cacheRoot=System.IO.Path.Combine(data,"wps-edits");
        menu.DropDownOpening+=(_,_)=>BuildMenu();
        timer.Tick+=async(_,_)=>await PollAsync();timer.Start();
    }
    public ToolStripMenuItem Menu=>menu;
    public bool HasActive=>sessions.Count>0;
    public string CacheRoot=>cacheRoot;
    static Stamp Stat(string path){
        var f=new FileInfo(path);if(!f.Exists)throw new IOException("本地副本暂不可读取");
        return new Stamp(f.Length,f.LastWriteTimeUtc.Ticks);
    }
    static string CType(string component)=>component switch{"word"=>"wps.exe","cell"=>"et.exe","slide"=>"wpp.exe","pdf"=>"wpspdf.exe",_=>throw new InvalidOperationException("不支持的 WPS 组件")};
    static IEnumerable<string> InstallRoots(){
        // App Paths and uninstall InstallLocation allow custom installations; standard
        // Kingsoft locations cover per-user installations without App Paths.
        foreach(var hive in new[]{RegistryHive.CurrentUser,RegistryHive.LocalMachine})
        foreach(var view in new[]{RegistryView.Registry64,RegistryView.Registry32}){
            var paths=new List<string>();
            try{
                using var root=RegistryKey.OpenBaseKey(hive,view);
                foreach(string exe in new[]{"wps.exe","et.exe","wpp.exe","wpspdf.exe"}){
                    using var k=root.OpenSubKey(@"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\"+exe);
                    if(k?.GetValue(null) is string raw){string p=Environment.ExpandEnvironmentVariables(raw.Trim().Trim('"'));if(Path.IsPathFullyQualified(p))paths.Add(Path.GetDirectoryName(p)!);}
                }
                using var uninstall=root.OpenSubKey(@"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall");
                if(uninstall!=null)foreach(string name in uninstall.GetSubKeyNames()){
                    using var k=uninstall.OpenSubKey(name);
                    string display=k?.GetValue("DisplayName") as string??"";
                    if((display.Contains("WPS",StringComparison.OrdinalIgnoreCase)||display.Contains("Kingsoft",StringComparison.OrdinalIgnoreCase)||display.Contains("金山办公"))&&k?.GetValue("InstallLocation") is string loc&&Path.IsPathFullyQualified(loc))paths.Add(loc);
                }
            }catch(Exception){}
            foreach(var p in paths)yield return p;
        }
        foreach(var root in new[]{Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles),Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86)}){
            if(root.Length>0)yield return Path.Combine(root,"Kingsoft","WPS Office");
        }
    }
    static string ResolveExe(string type){
        string target=CType(type);
        foreach(string dir in InstallRoots().Distinct(StringComparer.OrdinalIgnoreCase)){
            var candidates=new List<string>{dir,Path.Combine(dir,"office6")};
            try{if(Directory.Exists(dir))foreach(var child in Directory.EnumerateDirectories(dir).OrderByDescending(x=>x).Take(40)){candidates.Add(child);candidates.Add(Path.Combine(child,"office6"));}}catch{}
            foreach(string c in candidates){
                var path=Path.Combine(c,target);
                if(File.Exists(path))return Path.GetFullPath(path);
            }
        }
        // Current WPS exposes a separate PDF component, but older releases can
        // open PDFs via WPS Writer.
        if(type=="pdf")try{return ResolveExe("word");}catch{}
        throw new InvalidOperationException("没有检测到对应的 WPS Office 组件，请安装正版 WPS 后重试。");
    }
    static string SafeName(string name){
        var ext=Path.GetExtension(name).ToLowerInvariant();
        string[] allowed={".doc",".docx",".docm",".dot",".dotx",".dotm",".odt",".ott",".rtf",".fodt",".sxw",".stw",".wps",".wpt",".xls",".xlsx",".xlsm",".xlsb",".xlt",".xltx",".xltm",".ods",".ots",".fods",".sxc",".csv",".tsv",".et",".ett",".ppt",".pptx",".pptm",".pot",".potx",".potm",".pps",".ppsx",".ppsm",".odp",".otp",".fodp",".sxi",".dps",".dpt",".pdf"};
        if(!allowed.Contains(ext))throw new InvalidOperationException("不允许的 WPS 文件格式");
        string cleaned=new string(name.Select(ch=>Path.GetInvalidFileNameChars().Contains(ch)||char.IsControl(ch)?'_':ch).ToArray()).Trim().TrimEnd('.');
        if(cleaned.Length>130)cleaned=cleaned[..Math.Min(100,cleaned.Length)]+ext;
        if(cleaned.Length==0||Path.GetExtension(cleaned).ToLowerInvariant()!=ext)cleaned="文档"+ext;
        var baseName=cleaned.Split('.')[0];
        if(System.Text.RegularExpressions.Regex.IsMatch(baseName,@"^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])$",System.Text.RegularExpressions.RegexOptions.IgnoreCase))cleaned="文档-"+cleaned;
        return cleaned;
    }
    static void Launch(string exe,string path){
        var psi=new ProcessStartInfo(exe){UseShellExecute=false,WorkingDirectory=Path.GetDirectoryName(exe)!};
        psi.ArgumentList.Add(path);using var process=Process.Start(psi)??throw new InvalidOperationException("无法启动本地 WPS");
    }
    HttpRequestMessage Request(HttpMethod method,string origin,string endpoint,string token){
        var u=new Uri(origin,UriKind.Absolute);
        if((u.Scheme!="https"&&u.Scheme!="http")||u.UserInfo!=""||u.AbsolutePath!="/"||u.Query!=""||u.Fragment!="")throw new InvalidOperationException("后端地址无效");
        var r=new HttpRequestMessage(method,new Uri(u,"/api/editor-wps/"+endpoint));
        r.Headers.Add("X-IPSync-WPS-Session",token);return r;
    }
    static async Task Check(HttpResponseMessage response){
        if(response.IsSuccessStatusCode)return;
        string error="IP Sync 返回 HTTP "+(int)response.StatusCode;
        try{
            if(response.Content.Headers.ContentLength is long len&&len<=16384){
                using var doc=JsonDocument.Parse(await response.Content.ReadAsByteArrayAsync());
                if(doc.RootElement.TryGetProperty("error",out var e)&&e.GetString() is string message)error=message;
            }
        }catch{}
        throw new InvalidOperationException(error);
    }
    async Task Revoke(string origin,string token){
        try{using var rq=Request(HttpMethod.Post,origin,"close",token);rq.Content=new ByteArrayContent(Array.Empty<byte>());using var rs=await http.SendAsync(rq);}catch{}
    }
    public async Task<string> OpenAsync(string origin,string token){
        if(disposed)throw new InvalidOperationException("本地 WPS 编辑已退出");
        if(!System.Text.RegularExpressions.Regex.IsMatch(token,@"^[A-Za-z0-9_-]{43}$"))throw new InvalidOperationException("编辑授权无效");
        if(sessions.TryGetValue(token,out var current)){Launch(current.Exe,current.Path);return current.Status;}
        if(sessions.Count>=16){await Revoke(origin,token);throw new InvalidOperationException("本地 WPS 文档较多，请先在系统托盘结束不再使用的任务。");}
        string? file=null;bool opened=false;
        try{
            string name,component;bool editable;
            using(var request=Request(HttpMethod.Get,origin,"meta",token))
            using(var response=await http.SendAsync(request)){
                await Check(response);using var doc=JsonDocument.Parse(await response.Content.ReadAsByteArrayAsync());
                var m=doc.RootElement;name=SafeName(m.GetProperty("name").GetString()??"");component=m.GetProperty("component").GetString()??"";editable=m.GetProperty("editable").GetBoolean();
            }
            var exe=ResolveExe(component);
            string directory=Path.Combine(cacheRoot,Guid.NewGuid().ToString("N"));Directory.CreateDirectory(directory);file=Path.Combine(directory,name);
            using(var request=Request(HttpMethod.Get,origin,"file",token))
            using(var response=await http.SendAsync(request,HttpCompletionOption.ResponseHeadersRead)){
                await Check(response);if(response.Content.Headers.ContentLength>MaxBytes)throw new InvalidOperationException("文件超过 256 MB");
                await using var input=await response.Content.ReadAsStreamAsync();
                await using var output=new FileStream(file,FileMode.CreateNew,FileAccess.Write,FileShare.None,65536,true);
                var buffer=new byte[65536];long total=0;int n;
                while((n=await input.ReadAsync(buffer.AsMemory()))>0){total+=n;if(total>MaxBytes)throw new InvalidOperationException("文件超过 256 MB");await output.WriteAsync(buffer.AsMemory(0,n));}
                if(response.Content.Headers.ContentLength is long bytes&&bytes!=total)throw new IOException("文件下载不完整");
            }
            string hash;using(var source=File.OpenRead(file))hash=Convert.ToHexString(await SHA256.HashDataAsync(source));
            var stamp=Stat(file);
            if(!editable)File.SetAttributes(file,File.GetAttributes(file)|FileAttributes.ReadOnly);
            Launch(exe,file);
            var entry=new Entry{Origin=origin,Token=token,Name=name,Path=file,Exe=exe,Editable=editable,Hash=hash,Sent=stamp,Seen=stamp,SeenAt=DateTime.UtcNow,Status=editable?"等待 WPS 保存":"只读查看"};
            sessions[token]=entry;opened=true;UpdateMenu();return editable?"已用 WPS 打开。每次保存后自动回传，托盘可检查同步状态。":"已用 WPS 只读打开。原存储不支持安全回写。";
        }finally{if(!opened)await Revoke(origin,token);}
    }
    void UpdateMenu(){menu.Text="本地 WPS 文档 ("+sessions.Count+")";}
    void BuildMenu(){
        menu.DropDownItems.Clear();
        if(sessions.Count==0){menu.DropDownItems.Add(new ToolStripMenuItem("暂无编辑文档"){Enabled=false});}
        foreach(var e in sessions.Values.ToArray()){
            string title=e.Name.Length>32?e.Name[..29]+"…":e.Name;
            var item=new ToolStripMenuItem(title+" · "+e.Status){ToolTipText=e.Path};
            var upload=new ToolStripMenuItem("立即回传"){Enabled=e.Editable&&!e.Busy};
            upload.Click+=async(_,_)=>{if(await SyncAsync(e,true))notify("已核对 "+e.Name+" 的保存状态。",false);};
            var open=new ToolStripMenuItem("重新打开本地副本");open.Click+=(_,_)=>{try{Launch(e.Exe,e.Path);}catch(Exception ex){notify(ex.Message,true);}};
            var folder=new ToolStripMenuItem("打开副本所在目录");folder.Click+=(_,_)=>{try{Process.Start(new ProcessStartInfo(Path.GetDirectoryName(e.Path)!){UseShellExecute=true});}catch(Exception ex){notify(ex.Message,true);}};
            var stop=new ToolStripMenuItem("结束编辑同步（保留副本）"){Enabled=!e.Busy};
            stop.Click+=async(_,_)=>{if(e.Busy)return;if(e.Editable&&!await SyncAsync(e,true)&&!NativeDialog.Confirm(owner,"回传未完成","本地副本已保留，结束后不再自动上传。是否结束同步？","结束同步"))return;await Revoke(e.Origin,e.Token);sessions.Remove(e.Token);UpdateMenu();notify("已结束同步，本地副本仍保存在缓存目录。",false);};
            item.DropDownItems.AddRange(new ToolStripItem[]{upload,open,folder,stop});menu.DropDownItems.Add(item);
        }
        menu.DropDownItems.Add(new ToolStripSeparator());
        var drafts=new ToolStripMenuItem("打开 WPS 副本目录");drafts.Click+=(_,_)=>{try{Directory.CreateDirectory(cacheRoot);Process.Start(new ProcessStartInfo(cacheRoot){UseShellExecute=true});}catch(Exception ex){notify(ex.Message,true);}};menu.DropDownItems.Add(drafts);
    }
    async Task PollAsync(){
        if(disposed||ticking)return;ticking=true;
        try{foreach(var entry in sessions.Values.ToArray())if(entry.Editable&&!entry.Busy)await SyncAsync(entry,false);}
        finally{ticking=false;}
    }
    async Task<bool> SyncAsync(Entry e,bool force){
        if(disposed||e.Busy||!sessions.ContainsKey(e.Token))return false;
        if(!e.Editable)return true;
        Stamp stamp;
        try{stamp=Stat(e.Path);}catch(IOException){if(force)notify("本地文件暂不可读取，请稍后重试。副本不会被删除。",true);return false;}
        if(stamp==e.Sent&&!force)return true;
        if(!force){
            if(stamp!=e.Seen){e.Seen=stamp;e.SeenAt=DateTime.UtcNow;return true;}
            if(DateTime.UtcNow-e.SeenAt<TimeSpan.FromSeconds(2)||e.Failed==stamp)return true;
        }
        e.Busy=true;
        try{
            if(stamp.Length<0||stamp.Length>MaxBytes)throw new InvalidOperationException("文件超过 256 MB，已保留本地副本");
            byte[] raw;
            await using(var f=new FileStream(e.Path,FileMode.Open,FileAccess.Read,FileShare.ReadWrite|FileShare.Delete,65536,true)){
                if(f.Length!=stamp.Length)throw new IOException("文件正在写入");
                raw=new byte[(int)stamp.Length];await f.ReadExactlyAsync(raw);
            }
            if(Stat(e.Path)!=stamp)throw new IOException("文件正在写入");
            string hash=Convert.ToHexString(SHA256.HashData(raw));
            if(hash==e.Hash){e.Sent=stamp;e.Failed=null;return true;}
            e.Status="正在回传";
            using var rq=Request(HttpMethod.Post,e.Origin,"file",e.Token);
            rq.Content=new ByteArrayContent(raw);rq.Content.Headers.ContentType=new System.Net.Http.Headers.MediaTypeHeaderValue("application/octet-stream");
            using var response=await http.SendAsync(rq);await Check(response);
            e.Hash=hash;e.Sent=stamp;e.Failed=null;e.Status="已保存 "+DateTime.Now.ToString("HH:mm:ss");
            if(DateTime.UtcNow-e.LastToast>TimeSpan.FromSeconds(15)){notify(e.Name+" 已回传并核验。",false);e.LastToast=DateTime.UtcNow;}
            return true;
        }catch(IOException){if(force)notify("文件正在写入，请稍后重试。",true);return false;}
        catch(Exception ex){
            bool first=e.Failed!=stamp;e.Status="回传失败（保留副本）";e.Failed=stamp;
            if(first||force)notify(e.Name+"："+ex.Message+"；本地副本已保留，可从托盘打开。",true);
            return false;
        }finally{e.Busy=false;}
    }
    public void Dispose(){disposed=true;timer.Stop();timer.Dispose();http.Dispose();}
}
