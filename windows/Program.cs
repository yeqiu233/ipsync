using System.Diagnostics;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

static class Program {
    [STAThread] static void Main() {
        ApplicationConfiguration.Initialize();
        string root=AppContext.BaseDirectory;
        string key=Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(Path.GetFullPath(root).ToUpperInvariant())));
        using var mutex=new Mutex(true,@"Local\IPSync-"+key,out bool first);
        if(!first){MessageBox.Show("此目录中的 IP Sync 已经运行。","IP Sync");return;}
        try { Application.Run(new Desktop(root)); }
        catch(Exception ex){MessageBox.Show(ex.Message,"IP Sync 启动失败",MessageBoxButtons.OK,MessageBoxIcon.Error);}
    }
}
sealed class Desktop : Form {
    readonly string root, data, ready;
    readonly WebView2 view=new(){Dock=DockStyle.Fill};
    readonly Label status=new(){Dock=DockStyle.Fill,TextAlign=ContentAlignment.MiddleCenter,Text="正在启动 IP Sync…"};
    readonly NotifyIcon tray=new(){Text="IP Sync"};
    readonly Icon brandIcon=Icon.ExtractAssociatedIcon(Application.ExecutablePath) ?? (Icon)SystemIcons.Application.Clone();
    Process? host;
    bool exiting;
    readonly HashSet<string> allowedBackends=new(StringComparer.OrdinalIgnoreCase);
    readonly HashSet<string> trustedBackends=new(StringComparer.OrdinalIgnoreCase);
    string TrustFile=>Path.Combine(data,"desktop-trusted-backends.json");
    void LoadTrust(){try{foreach(var value in JsonSerializer.Deserialize<string[]>(File.ReadAllText(TrustFile))??Array.Empty<string>()){if(Uri.TryCreate(value,UriKind.Absolute,out var u)&&(u.Scheme=="http"||u.Scheme=="https")&&u.UserInfo==""&&u.AbsolutePath=="/"&&u.Query==""&&u.Fragment=="")trustedBackends.Add(u.GetLeftPart(UriPartial.Authority));}}catch{}}
    void SaveTrust(){try{var temp=TrustFile+".tmp";File.WriteAllText(temp,JsonSerializer.Serialize(trustedBackends));File.Move(temp,TrustFile,true);}catch{}}
    public Desktop(string root){
        this.root=root;data=Path.Combine(root,"data");ready=Path.Combine(data,"desktop-ready.json");
        Icon=brandIcon;tray.Icon=brandIcon;tray.Visible=true;
        Text="IP Sync";Width=1320;Height=880;MinimumSize=new Size(850,580);
        Directory.CreateDirectory(data);LoadTrust();
        Controls.Add(view);Controls.Add(status);status.BringToFront();
        var menu=new ContextMenuStrip();
        menu.Items.Add("打开 IP Sync",null,(_,_)=>ShowWindow());
        menu.Items.Add("打开数据目录",null,(_,_)=>Process.Start(new ProcessStartInfo(data){UseShellExecute=true}));
        menu.Items.Add("更新令牌设置",null,(_,_)=>ConfigureToken());
        menu.Items.Add("退出",null,(_,_)=>{exiting=true;Close();});
        menu.Items.Add("返回本地后端",null,(_,_)=>{if(view.CoreWebView2!=null&&File.Exists(ready)){try{using var doc=JsonDocument.Parse(File.ReadAllText(ready));view.Source=new Uri("http://127.0.0.1:"+doc.RootElement.GetProperty("port").GetInt32()+"/");ShowWindow();}catch{}}});
        tray.ContextMenuStrip=menu;tray.DoubleClick+=(_,_)=>ShowWindow();
        Shown+=async(_,_)=>await StartAsync();
        FormClosing+=Closing;
    }
    void ShowWindow(){Show();WindowState=FormWindowState.Normal;Activate();}
    void ConfigureToken(){
        using var dialog=new Form(){Text="GitHub 更新令牌（可选，Contents 只读）",Width=510,Height=150,StartPosition=FormStartPosition.CenterScreen};
        var input=new TextBox(){Dock=DockStyle.Top,UseSystemPasswordChar=true};
        var save=new Button(){Text="保存（留空使用公开访问）",Dock=DockStyle.Bottom,DialogResult=DialogResult.OK};
        dialog.Controls.Add(input);dialog.Controls.Add(save);dialog.AcceptButton=save;
        if(dialog.ShowDialog(this)==DialogResult.OK){
            var path=Path.Combine(root,"update-token.txt");
            if(string.IsNullOrWhiteSpace(input.Text))File.Delete(path);else File.WriteAllText(path,input.Text.Trim(),new UTF8Encoding(false));
        }
    }
    async Task StartAsync(){
        try{
            string env=Path.Combine(root,".env");
            if(!File.Exists(env)){
                string pwd=Convert.ToHexString(RandomNumberGenerator.GetBytes(16)).ToLowerInvariant();
                File.WriteAllText(env,"WEBUI_USERNAME=admin\nWEBUI_PASSWORD="+pwd+"\n",new UTF8Encoding(false));
                using var login=new Form(){Text="首次启动 · 管理员账号",Width=520,Height=180,StartPosition=FormStartPosition.CenterScreen};
                var text=new TextBox(){Dock=DockStyle.Top,ReadOnly=true,Multiline=true,Height=65,Text="账号：admin\r\n密码："+pwd};
                var ok=new Button(){Text="已记录，继续",Dock=DockStyle.Bottom,DialogResult=DialogResult.OK};login.Controls.Add(text);login.Controls.Add(ok);login.AcceptButton=ok;login.ShowDialog(this);
            }
            File.Delete(ready);
            var psi=new ProcessStartInfo(Path.Combine(root,"runtime","python.exe")){WorkingDirectory=root,UseShellExecute=false,CreateNoWindow=true,RedirectStandardInput=true};
            psi.ArgumentList.Add(Path.Combine(root,"windows","host.py"));psi.ArgumentList.Add(root);
            host=Process.Start(psi)??throw new Exception("无法启动后端");
            int port=0;
            for(int i=0;i<180;i++){
                if(host.HasExited)throw new Exception("后端退出，请查看 data/desktop.log");
                if(File.Exists(ready)){try{using var doc=JsonDocument.Parse(File.ReadAllText(ready));port=doc.RootElement.GetProperty("port").GetInt32();if(port>0)break;}catch{}}
                await Task.Delay(500);
            }
            if(port<=0)throw new Exception("后端启动超时，请查看 data/desktop.log");
            string origin="http://127.0.0.1:"+port;
            try{
                var environment=await CoreWebView2Environment.CreateAsync(userDataFolder:Path.Combine(data,"webview"));
                await view.EnsureCoreWebView2Async(environment);
                await ConfigureWebView(view,environment,origin);
                view.Source=new Uri(origin+"/");status.Visible=false;
            }catch{
                status.Text="WebView2 不可用，已在默认浏览器打开。安装 Microsoft Edge WebView2 Runtime 后可使用独立窗口。";
                OpenExternal(origin+"/");
            }
        }catch(Exception ex){status.Text=ex.Message;MessageBox.Show(ex.Message,"启动失败");}
    }
    async Task ConfigureWebView(WebView2 control,CoreWebView2Environment environment,string origin){
        var allowed=allowedBackends;allowed.Add(origin);
        string? Site(string uri){
            if(!Uri.TryCreate(uri,UriKind.Absolute,out var u)||(u.Scheme!="http"&&u.Scheme!="https")||!string.IsNullOrEmpty(u.UserInfo))return null;
            return u.GetLeftPart(UriPartial.Authority);
        }
        bool Local(string uri)=>uri=="about:blank"||(Site(uri) is string site&&allowed.Contains(site))||(uri.StartsWith("blob:",StringComparison.Ordinal)&&Site(uri.Substring(5)) is string blobSite&&allowed.Contains(blobSite));
        bool BackendSwitch(string uri){
            if(!Uri.TryCreate(uri,UriKind.Absolute,out var u)||Site(uri) is not string target||u.AbsolutePath!="/"||!string.IsNullOrEmpty(u.Query)||!u.Fragment.StartsWith("#ipsync-instances=",StringComparison.Ordinal)||u.Fragment.Length>16000)return false;
            if(Site(control.CoreWebView2.Source??"") is not string from||!allowed.Contains(from))return false;
            try{
                using var doc=JsonDocument.Parse(Uri.UnescapeDataString(u.Fragment.Substring("#ipsync-instances=".Length)));
                if(doc.RootElement.GetProperty("v").GetInt32()!=1)return false;
                var entries=doc.RootElement.GetProperty("instances");if(entries.GetArrayLength()>20)return false;
                var origins=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                foreach(var entry in entries.EnumerateArray()){
                    string? value=entry.GetProperty("origin").GetString();
                    if(value==null||Site(value) is not string site||!Uri.TryCreate(value,UriKind.Absolute,out var parsed)||parsed.AbsolutePath!="/"||parsed.Query!=""||parsed.Fragment!="")return false;
                    origins.Add(site);
                }
                if(!origins.Contains(from)||!origins.Contains(target))return false;
                if(!allowed.Contains(target)&&!trustedBackends.Contains(target)){
                    if(MessageBox.Show(this,"首次信任此后端？\n"+target+"\n后续切换不再询问。","首次后端授权",MessageBoxButtons.OKCancel,MessageBoxIcon.Question)!=DialogResult.OK)return false;
                    trustedBackends.Add(target);SaveTrust();
                }
                allowed.Add(target);return true;
            }catch{return false;}
        }
        control.CoreWebView2.Settings.AreHostObjectsAllowed=false;
        control.CoreWebView2.Settings.IsWebMessageEnabled=true;
        await control.CoreWebView2.AddScriptToExecuteOnDocumentCreatedAsync("if(window.top===window)Object.defineProperty(window,'ipSyncDesktopNavigation',{value:true,writable:false,configurable:false});");
        control.CoreWebView2.WebMessageReceived+=(_,e)=>{
            try{
                if(Site(e.Source) is not string from||!allowed.Contains(from)||!string.Equals(from,Site(control.CoreWebView2.Source),StringComparison.OrdinalIgnoreCase))return;
                if(e.WebMessageAsJson.Length>24000)return;
                using var doc=JsonDocument.Parse(e.WebMessageAsJson);
                var msg=doc.RootElement;if(msg.GetProperty("type").GetString()!="ipsync-backend-switch")return;
                var destination=msg.GetProperty("destination").GetString();
                if(destination==null||!BackendSwitch(destination)){control.CoreWebView2.PostWebMessageAsJson("{\"type\":\"ipsync-backend-switch-failed\",\"message\":\"切换已取消或地址校验失败\"}");return;}
                control.CoreWebView2.Navigate(destination);
            }catch{try{control.CoreWebView2.PostWebMessageAsJson("{\"type\":\"ipsync-backend-switch-failed\",\"message\":\"切换后端失败\"}");}catch{}}
        };
        control.CoreWebView2.NavigationStarting+=(_,e)=>{if(!Local(e.Uri)&&!BackendSwitch(e.Uri)){e.Cancel=true;if(!e.Uri.Contains("#ipsync-instances="))OpenExternal(e.Uri);}};
        control.CoreWebView2.NewWindowRequested+=async(_,e)=>{
            if(e.Uri.Contains("#ipsync-instances=",StringComparison.Ordinal)){e.Handled=true;if(BackendSwitch(e.Uri))control.CoreWebView2.Navigate(e.Uri);return;}
            if(!Local(e.Uri)){e.Handled=true;OpenExternal(e.Uri);return;}
            var deferral=e.GetDeferral();
            Form? popup=null;
            try{
                popup=new Form(){Text="IP Sync",Icon=brandIcon,Width=1100,Height=760};
                var child=new WebView2(){Dock=DockStyle.Fill};popup.Controls.Add(child);popup.Show(this);
                await child.EnsureCoreWebView2Async(environment);
                await ConfigureWebView(child,environment,origin);
                child.CoreWebView2.WindowCloseRequested+=(_,_)=>popup.Close();
                e.NewWindow=child.CoreWebView2;e.Handled=true;
            }catch{popup?.Close();e.Handled=true;}
            finally{deferral.Complete();}
        };
    }
    static void OpenExternal(string uri){if(Uri.TryCreate(uri,UriKind.Absolute,out var u)&&(u.Scheme=="http"||u.Scheme=="https"))Process.Start(new ProcessStartInfo(uri){UseShellExecute=true});}
    void Closing(object? sender,FormClosingEventArgs e){
        if(!exiting&&e.CloseReason==CloseReason.UserClosing){e.Cancel=true;Hide();tray.ShowBalloonTip(1200,"IP Sync","仍在托盘后台运行，右键退出。",ToolTipIcon.Info);return;}
        tray.Visible=false;
        if(host!=null&&!host.HasExited){try{host.StandardInput.Close();if(!host.WaitForExit(120000)){MessageBox.Show("后台仍在完成任务，请勿强制终止。");e.Cancel=true;exiting=false;tray.Visible=true;return;}}catch{}}
        tray.Dispose();host?.Dispose();
    }
}
