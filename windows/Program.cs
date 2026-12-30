using System.Diagnostics;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

static class Program {
    [STAThread] static int Main(string[] args) {
        ApplicationConfiguration.Initialize();
        if(args.Length==1&&args[0]=="--dialog-smoke")return NativeDialog.SmokeTest()==0?NativeFullScreenWindow.SmokeTest():1;
        string root=AppContext.BaseDirectory;
        string key=Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(Path.GetFullPath(root).ToUpperInvariant())));
        using var mutex=new Mutex(true,@"Local\IPSync-"+key,out bool first);
        if(!first){NativeDialog.Notice(null,"IP Sync 已在运行","此目录中的 IP Sync 已经启动，可通过右下角托盘图标打开窗口。");return 0;}
        try { Application.Run(new Desktop(root)); return 0; }
        catch(Exception ex){NativeDialog.Notice(null,"IP Sync 启动失败","未能启动应用，请检查程序目录及运行环境。",ex.Message,error:true);return 1;}
    }
}
sealed class Desktop : Form {
    readonly string root, data, ready;
    readonly WebView2 view=new(){Dock=DockStyle.Fill};
    readonly Label status=new(){Dock=DockStyle.Fill,TextAlign=ContentAlignment.MiddleCenter,Text="正在启动 IP Sync…"};
    readonly NotifyIcon tray=new(){Text="IP Sync"};
    readonly Icon brandIcon=Icon.ExtractAssociatedIcon(Application.ExecutablePath) ?? (Icon)SystemIcons.Application.Clone();
    Process? host;
    readonly WpsDocuments wpsDocuments;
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
        wpsDocuments=new WpsDocuments(this,data,(message,error)=>tray.ShowBalloonTip(3000,"IP Sync · 本地 WPS",message.Length>240?message[..240]:message,error?ToolTipIcon.Warning:ToolTipIcon.Info));
        var menu=new ContextMenuStrip{ShowImageMargin=false,ShowCheckMargin=false,Padding=new Padding(5),Font=new Font("Microsoft YaHei UI",10F),BackColor=SystemColors.Window,ForeColor=SystemColors.WindowText};
        if(!SystemInformation.HighContrast)menu.Renderer=new ModernTrayRenderer();
        void Item(string title,Action action){
            var item=new ToolStripMenuItem(title){Padding=new Padding(12,5,18,5),Margin=new Padding(2,1,2,1)};
            item.Click+=(_,_)=>action();menu.Items.Add(item);
        }
        Item("打开 IP Sync",ShowWindow);
        Item("返回本地后端",()=>{if(view.CoreWebView2!=null&&File.Exists(ready)){try{using var doc=JsonDocument.Parse(File.ReadAllText(ready));view.Source=new Uri("http://127.0.0.1:"+doc.RootElement.GetProperty("port").GetInt32()+"/");ShowWindow();}catch{}}});
        Item("打开数据目录",()=>Process.Start(new ProcessStartInfo(data){UseShellExecute=true}));
        menu.Items.Add(new ToolStripSeparator());
        Item("查看账号密码",()=>_ = ShowCredentials());
        Item("更新令牌设置",ConfigureToken);
        Item("重新加载界面",()=>{ShowWindow();view.CoreWebView2?.Reload();});
        menu.Items.Add(wpsDocuments.Menu);
        menu.Items.Add(new ToolStripSeparator());
        Item("退出",()=>{exiting=true;Close();});
        tray.ContextMenuStrip=menu;tray.DoubleClick+=(_,_)=>ShowWindow();
        Shown+=async(_,_)=>await StartAsync();
        FormClosing+=Closing;
    }
    void ShowWindow(){Show();if(WindowState==FormWindowState.Minimized)WindowState=FormWindowState.Normal;Activate();}
    void ConfigureToken(){
        var path=Path.Combine(root,"update-token.txt");
        string original;
        try{original=File.Exists(path)?File.ReadAllText(path,Encoding.UTF8).Trim():"";}
        catch(Exception){
            NativeDialog.Notice(this,"读取令牌失败","无法读取已有更新令牌，请检查程序目录的访问权限。",error:true);
            return;
        }
        using var dialog=NativeDialog.Token(this,original);
        dialog.Primary.Click+=(_,_)=>{
            string token=dialog.Input!.Text.Trim();
            if(original.Length>0&&token.Length==0&&!NativeDialog.Confirm(dialog,"清除更新令牌","确定清除已有令牌，并恢复公开访问？","清除令牌"))return;
            try{
                if(token.Length==0)File.Delete(path);
                else if(token!=original)File.WriteAllText(path,token,new UTF8Encoding(false));
                dialog.DialogResult=DialogResult.OK;
            }catch(Exception){
                dialog.SetHint("保存失败，请检查程序目录的写入权限后重试。",true);
            }
        };
        if(dialog.Open(this)==DialogResult.OK)
            tray.ShowBalloonTip(1500,"IP Sync",dialog.Input!.Text.Trim().Length==0?"已恢复公开访问。":"更新令牌设置已保存。",ToolTipIcon.Info);
    }
    // The active, trusted WebView origin owns the account. Never read or send a local
    // bootstrap password to a remote backend or obtain passwords through a host object.
    async Task ShowCredentials(){
        try{
            var source=view.Source;
            string? origin=source?.GetLeftPart(UriPartial.Authority);
            if(view.CoreWebView2!=null&&origin!=null&&allowedBackends.Contains(origin)){
                ShowWindow();
                var opened=await view.CoreWebView2.ExecuteScriptAsync("typeof window.ipSyncManageAccount==='function' ? window.ipSyncManageAccount() : false");
                if(opened=="true")return;
            }
            // Preserve the original local bootstrap recovery feature only for the
            // actual local backend, and only before an account has been rotated.
            string? localOrigin=null;
            if(File.Exists(ready)){
                using var doc=JsonDocument.Parse(File.ReadAllText(ready));
                localOrigin="http://127.0.0.1:"+doc.RootElement.GetProperty("port").GetInt32();
            }
            if(localOrigin!=null&&(origin==localOrigin||view.CoreWebView2==null)&&!File.Exists(Path.Combine(data,"web-account.json"))){
                string username="admin",password="";
                foreach(var line in File.ReadLines(Path.Combine(root,".env"),Encoding.UTF8)){
                    if(line.TrimStart().StartsWith("#"))continue;
                    int split=line.IndexOf('=');if(split<0)continue;
                    string key=line[..split].Trim(),value=line[(split+1)..].Trim().Trim('"').Trim('\'');
                    if(key=="WEBUI_USERNAME")username=value;
                    if(key=="WEBUI_PASSWORD")password=value;
                }
                if(username.Length>0&&password.Length>0){
                    using var dialog=NativeDialog.Credentials(this,username,password);
                    dialog.Open(this);return;
                }
            }
            NativeDialog.Notice(this,"查看账号密码","请先登录当前连接的后端，再从托盘打开账号管理。远程后端也须升级至支持账号管理的版本。");
        }catch(Exception){NativeDialog.Notice(this,"账号管理无法打开","请确认当前后端已连接并登录，再重试。",error:true);}
    }
    async Task StartAsync(){
        try{
            string env=Path.Combine(root,".env");
            if(!File.Exists(env)){
                using var setup=NativeDialog.SetupLogin(this);
                if(setup.Open(this)!=DialogResult.OK){exiting=true;Close();return;}
                // Create only after validation and confirmation. Never replace an existing .env.
                string tmp=env+"."+Guid.NewGuid().ToString("N")+".tmp";
                try{
                    File.WriteAllText(tmp,"WEBUI_USERNAME="+setup.Username!.Text+"\nWEBUI_PASSWORD="+setup.Input!.Text+"\n",new UTF8Encoding(false));
                    File.Move(tmp,env,false);
                }finally{if(File.Exists(tmp))File.Delete(tmp);}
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
        }catch(Exception ex){status.Text="启动失败，请检查运行环境或日志。";NativeDialog.Notice(this,"后端启动失败","请检查程序目录、运行环境和 data/desktop.log。",ex.Message,error:true);}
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
                    if(!NativeDialog.Confirm(this,"首次后端授权","请确认这是你信任的 IP Sync 后端。授权后，下次切换到此地址不再询问。","信任并连接",target))return false;
                    trustedBackends.Add(target);SaveTrust();
                }
                allowed.Add(target);return true;
            }catch{return false;}
        }
        // HTML fullscreen alone fills the WebView, not the containing Windows window.
        // Each WebView (including popup windows) owns its own monitor/window state.
        var owner=control.FindForm()??throw new InvalidOperationException("WebView has no host window");
        var fullScreen=new NativeFullScreenWindow(owner);
        var core=control.CoreWebView2;
        core.ContainsFullScreenElementChanged+=(_,_)=>{
            if(core.ContainsFullScreenElement&&owner.Visible&&Site(core.Source) is string site&&allowed.Contains(site))
                fullScreen.Enter();
            else fullScreen.Exit();
        };
        core.NavigationCompleted+=(_,_)=>{if(!core.ContainsFullScreenElement)fullScreen.Exit();};
        core.ProcessFailed+=(_,e)=>{
            if(e.ProcessFailedKind is CoreWebView2ProcessFailedKind.BrowserProcessExited or CoreWebView2ProcessFailedKind.RenderProcessExited)
                fullScreen.Exit();
        };
        owner.VisibleChanged+=async(_,_)=>{
            if(owner.Visible||!fullScreen.Active)return;
            fullScreen.Exit();
            try{await core.ExecuteScriptAsync("if(document.fullscreenElement)document.exitFullscreen().catch(()=>{});");}catch{}
        };
        control.CoreWebView2.Settings.AreHostObjectsAllowed=false;
        control.CoreWebView2.Settings.IsWebMessageEnabled=true;
        await control.CoreWebView2.AddScriptToExecuteOnDocumentCreatedAsync("if(window.top===window){Object.defineProperty(window,'ipSyncDesktopNavigation',{value:true,writable:false,configurable:false});Object.defineProperty(window,'ipSyncNativeWps',{value:true,writable:false,configurable:false});}");
        control.CoreWebView2.WebMessageReceived+=async(_,e)=>{
            try{
                if(Site(e.Source) is not string from||!allowed.Contains(from)||!string.Equals(from,Site(control.CoreWebView2.Source),StringComparison.OrdinalIgnoreCase))return;
                if(e.WebMessageAsJson.Length>24000)return;
                using var doc=JsonDocument.Parse(e.WebMessageAsJson);
                var msg=doc.RootElement;string? type=msg.GetProperty("type").GetString();
                if(type=="ipsync-wps-open"){
                    string? requestId=msg.GetProperty("requestId").GetString(),token=msg.GetProperty("session").GetString();
                    if(requestId==null||requestId.Length>80||token==null||!System.Text.RegularExpressions.Regex.IsMatch(token,@"^[A-Za-z0-9_-]{43}$"))return;
                    bool ok=false;string message;
                    try{message=await wpsDocuments.OpenAsync(from,token);ok=true;}catch(Exception ex){message=ex.Message;}
                    if(!control.IsDisposed&&string.Equals(from,Site(core.Source),StringComparison.OrdinalIgnoreCase)){
                        core.PostWebMessageAsJson(JsonSerializer.Serialize(new{type="ipsync-wps-open-result",requestId,ok,message}));
                    }
                    return;
                }
                if(type!="ipsync-backend-switch")return;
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
        if(exiting&&wpsDocuments.HasActive&&!NativeDialog.Confirm(this,"仍有本地 WPS 文档","退出后将停止 WPS 保存回传。本地副本会保留，可从数据目录恢复。是否退出？","退出")){e.Cancel=true;exiting=false;return;}
        tray.Visible=false;
        if(host!=null&&!host.HasExited){try{host.StandardInput.Close();if(!host.WaitForExit(120000)){NativeDialog.Notice(this,"后台任务尚未结束","后台仍在完成任务，请勿强制终止。任务结束后可再次尝试退出。");e.Cancel=true;exiting=false;tray.Visible=true;return;}}catch{}}
        wpsDocuments.Dispose();tray.Dispose();host?.Dispose();
    }
}


// Keep the native host and the HTML Fullscreen API in sync without rebuilding the
// WebView or touching the system taskbar globally.
sealed class NativeFullScreenWindow {
    readonly Form owner;
    Rectangle normalBounds;
    FormWindowState previousState;
    FormBorderStyle previousBorder;
    Size previousMinimum,previousMaximum;
    bool previousTopMost;
    public bool Active {get;private set;}
    public NativeFullScreenWindow(Form owner){
        this.owner=owner;
        // Let Alt+Tab work normally; reclaim the taskbar area when activated again.
        owner.Activated+=(_,_)=>{if(Active)owner.TopMost=true;};
        owner.Deactivate+=(_,_)=>{if(Active)owner.TopMost=previousTopMost;};
    }
    public void Enter(){
        if(Active||owner.IsDisposed||!owner.Visible)return;
        var display=Screen.FromControl(owner).Bounds; // Full monitor, not WorkingArea.
        previousState=owner.WindowState;
        normalBounds=previousState==FormWindowState.Normal?owner.Bounds:owner.RestoreBounds;
        previousBorder=owner.FormBorderStyle;
        previousMinimum=owner.MinimumSize;
        previousMaximum=owner.MaximumSize;
        previousTopMost=owner.TopMost;
        Active=true;
        owner.SuspendLayout();
        try{
            owner.WindowState=FormWindowState.Normal;
            owner.MinimumSize=Size.Empty;
            owner.MaximumSize=Size.Empty;
            owner.FormBorderStyle=FormBorderStyle.None;
            owner.Bounds=display;
            owner.TopMost=true;
        }finally{owner.ResumeLayout(true);}
    }
    public void Exit(){
        if(!Active)return;
        Active=false;
        if(owner.IsDisposed||owner.Disposing)return;
        owner.SuspendLayout();
        try{
            owner.TopMost=previousTopMost;
            owner.WindowState=FormWindowState.Normal;
            owner.FormBorderStyle=previousBorder;
            owner.MinimumSize=previousMinimum;
            owner.MaximumSize=previousMaximum;
            if(normalBounds.Width>0&&normalBounds.Height>0)owner.Bounds=normalBounds;
            owner.WindowState=previousState;
        }finally{owner.ResumeLayout(true);}
    }
    // Exercise native geometry in the existing Windows smoke-test entry point.
    public static int SmokeTest(){
        try{
            using var form=new Form{StartPosition=FormStartPosition.Manual,Bounds=new Rectangle(50,50,640,480),MinimumSize=new Size(320,240)};
            form.Show();Application.DoEvents();
            var full=new NativeFullScreenWindow(form);
            var initial=form.Bounds;
            var display=Screen.FromControl(form).Bounds;
            full.Enter();Application.DoEvents();
            if(!full.Active||form.FormBorderStyle!=FormBorderStyle.None||form.Bounds!=display||form.ClientSize!=display.Size)return 1;
            full.Enter();full.Exit();Application.DoEvents();
            if(full.Active||form.FormBorderStyle!=FormBorderStyle.Sizable||form.Bounds!=initial||form.TopMost||form.MinimumSize!=new Size(320,240))return 1;
            form.WindowState=FormWindowState.Maximized;Application.DoEvents();
            display=Screen.FromControl(form).Bounds;
            full.Enter();Application.DoEvents();
            if(form.Bounds!=display||form.WindowState!=FormWindowState.Normal)return 1;
            full.Exit();Application.DoEvents();
            if(full.Active||form.WindowState!=FormWindowState.Maximized||form.FormBorderStyle!=FormBorderStyle.Sizable||form.TopMost)return 1;
            return 0;
        }catch{return 1;}
    }
}

// Shared native dialog system. No dependency on the web frontend or network.
// Native tray menu retains keyboard navigation, system DPI scaling and accessibility.
sealed class ModernTrayRenderer : ToolStripProfessionalRenderer {
    static Color HoverColor=>Color.FromArgb(232,236,243);
    public ModernTrayRenderer():base(new TrayColors()){RoundedEdges=false;}
    protected override void OnRenderMenuItemBackground(ToolStripItemRenderEventArgs e){
        var r=new Rectangle(Point.Empty,e.Item.Size);
        using var brush=new SolidBrush(e.Item.Selected?HoverColor:SystemColors.Window);
        e.Graphics.FillRectangle(brush,r);
    }
    protected override void OnRenderItemText(ToolStripItemTextRenderEventArgs e){
        e.TextColor=e.Item.Enabled?SystemColors.WindowText:SystemColors.GrayText;
        base.OnRenderItemText(e);
    }
    sealed class TrayColors:ProfessionalColorTable{
        public override Color ToolStripDropDownBackground=>SystemColors.Window;
        public override Color MenuBorder=>Color.FromArgb(215,220,228);
        public override Color SeparatorDark=>Color.FromArgb(226,230,236);
        public override Color SeparatorLight=>SystemColors.Window;
        public override Color MenuItemSelected=>HoverColor;
        public override Color MenuItemBorder=>HoverColor;
    }
}
sealed class NativeDialog : Form {
    readonly TableLayoutPanel body;
    readonly Panel scroll;
    readonly FlowLayoutPanel actions;
    readonly Label hint;
    readonly Font uiFont, titleFont, setupLabelFont;
    readonly bool setupStyle;
    readonly Color surface=SystemColors.Window;
    readonly Color foreground=SystemColors.WindowText;
    readonly Color accent=SystemInformation.HighContrast?SystemColors.Highlight:Color.FromArgb(108,65,177);
    readonly Color muted=SystemInformation.HighContrast?SystemColors.WindowText:Color.FromArgb(95,101,115);
    readonly Color danger=SystemInformation.HighContrast?SystemColors.WindowText:Color.FromArgb(170,46,57);
    readonly Icon? ownedIcon;
    Bitmap? setupBrandImage;
    public Button Primary {get;}
    public TextBox? Input {get;private set;}
    public TextBox? Username {get;private set;}
    TextBox? Confirmation {get;set;}

    NativeDialog(Form? owner,string title,string description,string primaryText,string? cancelText,int height,bool error=false,bool autoClose=true,bool setupStyle=false){
        this.setupStyle=setupStyle;
        Text=title;
        ownedIcon=owner==null?Icon.ExtractAssociatedIcon(Application.ExecutablePath):null;
        Icon=owner?.Icon??ownedIcon??SystemIcons.Application;
        FormBorderStyle=FormBorderStyle.Sizable;
        MinimizeBox=false;MaximizeBox=true;ShowInTaskbar=false;
        StartPosition=FormStartPosition.CenterScreen;
        AutoScaleDimensions=new SizeF(96,96);AutoScaleMode=AutoScaleMode.Dpi;
        uiFont=new Font("Microsoft YaHei UI",10.5F);
        titleFont=new Font(uiFont.FontFamily,setupStyle?20F:17F,FontStyle.Bold);
        setupLabelFont=new Font(uiFont.FontFamily,10F,FontStyle.Bold);
        var backdrop=setupStyle&&!SystemInformation.HighContrast?Color.FromArgb(244,245,249):surface;
        Font=uiFont;BackColor=backdrop;ForeColor=foreground;
        ClientSize=setupStyle?new Size(560,586):new Size(720,Math.Max(330,height+130));
        MinimumSize=setupStyle?new Size(460,440):new Size(480,300);SizeGripStyle=SizeGripStyle.Show;

        var layout=new TableLayoutPanel{Dock=DockStyle.Fill,ColumnCount=1,RowCount=2,Margin=Padding.Empty,Padding=setupStyle?new Padding(20,20,20,18):new Padding(28,24,28,20),BackColor=backdrop};
        layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,100));
        layout.RowStyles.Add(new RowStyle(SizeType.Percent,100));
        layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        scroll=new Panel{Dock=DockStyle.Fill,AutoScroll=true,Margin=Padding.Empty,BackColor=surface};
        body=new TableLayoutPanel{Dock=DockStyle.Top,AutoSize=true,AutoSizeMode=AutoSizeMode.GrowAndShrink,ColumnCount=1,RowCount=0,Margin=Padding.Empty,Padding=setupStyle?new Padding(24,20,24,14):Padding.Empty,BackColor=surface};
        body.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,100));
        scroll.Controls.Add(body);
        layout.Controls.Add(scroll,0,0);

        if(setupStyle)AddSetupBrand();
        else Add(Caption("IP Sync  ·  "+(error?"异常提示":"系统提示"),muted,new Padding(0,0,0,8)));
        var heading=Caption(setupStyle?"创建管理员账号":title,error?danger:foreground,new Padding(0,0,0,8));
        heading.Font=titleFont;Add(heading);
        Add(Caption(description,muted,new Padding(0,0,0,setupStyle?18:16)));

        hint=Caption("",muted,new Padding(0,6,0,8));
        hint.Visible=false;
        Add(hint);

        actions=new FlowLayoutPanel{Dock=DockStyle.Fill,AutoSize=true,AutoSizeMode=AutoSizeMode.GrowAndShrink,FlowDirection=FlowDirection.RightToLeft,WrapContents=false,Margin=new Padding(0,setupStyle?14:12,0,0),BackColor=backdrop};
        Primary=MakeButton(primaryText,true,setupStyle?164:132);
        if(setupStyle)Primary.Height=44;
        Primary.Margin=new Padding(10,0,0,0);
        if(autoClose)Primary.DialogResult=DialogResult.OK;
        actions.Controls.Add(Primary);
        if(cancelText!=null){
            var cancel=MakeButton(cancelText,false,setupStyle?100:88);
            if(setupStyle){cancel.Height=44;cancel.BackColor=surface;}
            cancel.DialogResult=DialogResult.Cancel;
            actions.Controls.Add(cancel);CancelButton=cancel;
            AcceptButton=cancel; // Confirmation dialogs must not approve a trust decision by accident.
        }else AcceptButton=Primary;
        layout.Controls.Add(actions,0,1);
        Controls.Add(layout);
        scroll.SizeChanged+=(_,_)=>{WrapLabels();if(setupStyle&&!SystemInformation.HighContrast)RoundPanel(scroll,12);};
        DpiChanged+=(_,_)=>BeginInvoke(new Action(()=>{WrapLabels();if(setupStyle&&!SystemInformation.HighContrast)RoundPanel(scroll,12);}));
    }
    static System.Drawing.Drawing2D.GraphicsPath RoundedPath(RectangleF rect,float radius){
        var path=new System.Drawing.Drawing2D.GraphicsPath();
        float diameter=Math.Min(radius*2,Math.Min(rect.Width,rect.Height));
        if(diameter<=0){path.AddRectangle(rect);return path;}
        path.AddArc(rect.Left,rect.Top,diameter,diameter,180,90);
        path.AddArc(rect.Right-diameter,rect.Top,diameter,diameter,270,90);
        path.AddArc(rect.Right-diameter,rect.Bottom-diameter,diameter,diameter,0,90);
        path.AddArc(rect.Left,rect.Bottom-diameter,diameter,diameter,90,90);
        path.CloseFigure();return path;
    }
    static void RoundPanel(Panel panel,int radius){
        if(panel.ClientSize.Width<=0||panel.ClientSize.Height<=0)return;
        using var path=RoundedPath(new RectangleF(0,0,panel.ClientSize.Width,panel.ClientSize.Height),radius*panel.DeviceDpi/96f);
        var previous=panel.Region;panel.Region=new Region(path);previous?.Dispose();
    }
    void AddSetupBrand(){
        var row=new TableLayoutPanel{Dock=DockStyle.Fill,AutoSize=true,AutoSizeMode=AutoSizeMode.GrowAndShrink,ColumnCount=2,RowCount=1,Margin=new Padding(0,0,0,14),BackColor=surface};
        row.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));row.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,100));row.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        setupBrandImage=Icon.ToBitmap();
        var icon=new PictureBox{Image=setupBrandImage,SizeMode=PictureBoxSizeMode.Zoom,Size=new Size(40,40),Margin=new Padding(0,0,12,0),Anchor=AnchorStyles.Left,TabStop=false};
        var identity=new TableLayoutPanel{Dock=DockStyle.Fill,AutoSize=true,ColumnCount=1,RowCount=2,Margin=Padding.Empty,BackColor=surface};
        identity.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,100));identity.RowStyles.Add(new RowStyle(SizeType.AutoSize));identity.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        var name=Caption("IP Sync",accent,new Padding(0,0,0,1));name.Font=setupLabelFont;
        identity.Controls.Add(name,0,0);identity.Controls.Add(Caption("本地工作区  ·  首次配置",muted,Padding.Empty),0,1);
        row.Controls.Add(icon,0,0);row.Controls.Add(identity,1,0);Add(row);
    }
    Label Caption(string text,Color color,Padding margin)=>new(){
        Text=text,AutoSize=true,ForeColor=color,Margin=margin,UseMnemonic=false,
        MaximumSize=new Size(650,0)
    };
    void WrapLabels(){
        int width=Math.Max(100,scroll.ClientSize.Width-body.Padding.Horizontal-SystemInformation.VerticalScrollBarWidth-2);
        foreach(var label in body.Controls.OfType<Label>())
            if(label.MaximumSize.Width!=width)label.MaximumSize=new Size(width,0);
    }
    void Add(Control control){
        int row=body.RowCount++;
        body.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        body.Controls.Add(control,0,row);
    }
    void AddContent(Control control){
        body.SuspendLayout();
        // Keep the feedback label after all fields/notes.
        body.Controls.Remove(hint);
        int row=body.RowCount-1;
        body.Controls.Add(control,0,row);
        Add(hint);
        body.ResumeLayout(true);
    }
    Button MakeButton(string text,bool primary,int width=94){
        var b=new Button{Text=text,Width=width,Height=42,Margin=Padding.Empty,FlatStyle=FlatStyle.Flat,UseVisualStyleBackColor=false,
            BackColor=primary?accent:SystemColors.Control,ForeColor=primary?(SystemInformation.HighContrast?SystemColors.HighlightText:Color.White):foreground};
        b.FlatAppearance.BorderColor=SystemInformation.HighContrast?SystemColors.ControlDark:Color.FromArgb(219,224,231);
        b.FlatAppearance.BorderSize=primary?0:1;
        if(!SystemInformation.HighContrast){
            b.FlatAppearance.MouseOverBackColor=primary?Color.FromArgb(90,51,155):Color.FromArgb(234,238,244);b.Cursor=Cursors.Hand;
            void Round(){int diameter=Math.Max(8,(int)Math.Round(14*b.DeviceDpi/96.0));var rect=b.ClientRectangle;if(rect.Width<diameter||rect.Height<diameter)return;using var path=new System.Drawing.Drawing2D.GraphicsPath();path.AddArc(0,0,diameter,diameter,180,90);path.AddArc(rect.Width-diameter,0,diameter,diameter,270,90);path.AddArc(rect.Width-diameter,rect.Height-diameter,diameter,diameter,0,90);path.AddArc(0,rect.Height-diameter,diameter,diameter,90,90);path.CloseFigure();var old=b.Region;b.Region=new Region(path);old?.Dispose();}
            b.SizeChanged+=(_,_)=>Round();Round();
        }
        return b;
    }
    public void SetHint(string text,bool error=false){
        hint.Text=text;hint.ForeColor=error?danger:muted;hint.Visible=true;
        if(setupStyle&&error){body.PerformLayout();scroll.ScrollControlIntoView(hint);}
    }
    void Note(string text){
        var note=Caption(text,muted,new Padding(0,8,0,4));
        if(setupStyle){note.Anchor=AnchorStyles.Left|AnchorStyles.Right;note.Padding=new Padding(10,7,10,7);note.Margin=new Padding(0,2,0,2);if(!SystemInformation.HighContrast)note.BackColor=Color.FromArgb(246,243,251);}
        AddContent(note);
    }
    TextBox SetupField(string label,string value,bool secret){
        var caption=Caption(label,foreground,new Padding(0,0,0,6));caption.Font=setupLabelFont;AddContent(caption);
        var frame=new Panel{Name="SetupInputFrame",Height=46,Anchor=AnchorStyles.Left|AnchorStyles.Right,Margin=new Padding(0,0,0,13),Padding=new Padding(12,7,8,7),BackColor=surface};
        var row=new TableLayoutPanel{Dock=DockStyle.Fill,ColumnCount=secret?2:1,RowCount=1,Margin=Padding.Empty,BackColor=surface};
        row.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,100));if(secret)row.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));row.RowStyles.Add(new RowStyle(SizeType.Percent,100));
        var input=new TextBox{Text=value,UseSystemPasswordChar=secret,BorderStyle=BorderStyle.None,Anchor=AnchorStyles.Left|AnchorStyles.Right,AccessibleName=label,BackColor=surface,ForeColor=foreground,Margin=Padding.Empty};
        row.Controls.Add(input,0,0);
        if(secret){
            var reveal=new Button{Text="显示",AccessibleName="显示"+label,Width=58,Height=28,Margin=new Padding(4,0,0,0),FlatStyle=FlatStyle.Flat,UseVisualStyleBackColor=false,BackColor=surface,ForeColor=accent,Anchor=AnchorStyles.Right,TabStop=true};
            reveal.FlatAppearance.BorderSize=0;
            if(!SystemInformation.HighContrast){reveal.FlatAppearance.MouseOverBackColor=Color.FromArgb(245,241,251);reveal.Cursor=Cursors.Hand;}
            reveal.Click+=(_,_)=>{
                int start=input.SelectionStart,length=input.SelectionLength;
                input.UseSystemPasswordChar=!input.UseSystemPasswordChar;
                reveal.Text=input.UseSystemPasswordChar?"显示":"隐藏";reveal.AccessibleName=reveal.Text+label;input.Focus();
                input.Select(Math.Min(start,input.TextLength),Math.Min(length,Math.Max(0,input.TextLength-start)));
            };
            reveal.Enter+=(_,_)=>frame.Invalidate();reveal.Leave+=(_,_)=>frame.Invalidate();row.Controls.Add(reveal,1,0);
        }
        input.Enter+=(_,_)=>frame.Invalidate();input.Leave+=(_,_)=>frame.Invalidate();
        frame.Paint+=(_,e)=>{
            if(frame.ClientSize.Width<4||frame.ClientSize.Height<4)return;
            bool focus=frame.ContainsFocus;
            var color=focus?accent:SystemInformation.HighContrast?SystemColors.WindowText:Color.FromArgb(210,215,225);
            float scale=frame.DeviceDpi/96f;
            e.Graphics.SmoothingMode=System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
            using var border=RoundedPath(new RectangleF(scale,scale,frame.ClientSize.Width-2*scale,frame.ClientSize.Height-2*scale),8*scale);
            using var pen=new Pen(color,(focus?1.75f:1f)*scale);e.Graphics.DrawPath(pen,border);
        };
        frame.Click+=(_,_)=>input.Focus();row.Click+=(_,_)=>input.Focus();frame.Controls.Add(row);
        AddContent(frame);return input;
    }
    TextBox Field(string label,string value,bool secret,bool readOnly,bool copy){
        if(setupStyle&&!readOnly&&!copy)return SetupField(label,value,secret);
        AddContent(Caption(label,foreground,new Padding(0,0,0,6)));
        var row=new TableLayoutPanel{Dock=DockStyle.Fill,AutoSize=true,AutoSizeMode=AutoSizeMode.GrowAndShrink,ColumnCount=copy?2:1,RowCount=1,Margin=new Padding(0,0,0,8)};
        row.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,100));
        if(copy)row.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        row.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        var input=new TextBox{Text=value,ReadOnly=readOnly,UseSystemPasswordChar=secret,BorderStyle=BorderStyle.FixedSingle,Anchor=AnchorStyles.Left|AnchorStyles.Right,Margin=copy?new Padding(0,0,10,0):Padding.Empty,AccessibleName=label,BackColor=surface,ForeColor=foreground};
        row.Controls.Add(input,0,0);
        if(copy){
            var button=MakeButton("复制",false,78);button.Anchor=AnchorStyles.Right;
            button.Click+=(_,_)=>{
                try{if(input.Text.Length>0){Clipboard.SetText(input.Text);SetHint(label+"已复制，请妥善保管。");}}
                catch{SetHint("复制失败，请手动选中内容复制。",true);}
            };
            row.Controls.Add(button,1,0);
        }
        AddContent(row);
        if(secret){
            var reveal=new CheckBox{Text=label.Contains("令牌")?"显示令牌":"显示密码",AutoSize=true,Margin=new Padding(0,0,0,8)};
            reveal.CheckedChanged+=(_,_)=>input.UseSystemPasswordChar=!reveal.Checked;
            AddContent(reveal);
        }
        return input;
    }
    void Detail(string value){
        if(string.IsNullOrWhiteSpace(value))return;
        var box=new TextBox{Text=value,ReadOnly=true,Multiline=true,ScrollBars=ScrollBars.Vertical,WordWrap=true,Height=90,Anchor=AnchorStyles.Left|AnchorStyles.Right,Margin=new Padding(0,0,0,8),BackColor=SystemColors.ControlLightLight,AccessibleName="详细信息"};
        AddContent(box);
    }
    public DialogResult Open(Form? owner){
        StartPosition=owner!=null&&owner.Visible&&owner.WindowState!=FormWindowState.Minimized?FormStartPosition.CenterParent:FormStartPosition.CenterScreen;
        return StartPosition==FormStartPosition.CenterParent?ShowDialog(owner):ShowDialog();
    }
    protected override void OnLoad(EventArgs e){
        base.OnLoad(e);
        var work=Screen.FromControl(this).WorkingArea;
        MinimumSize=new Size(Math.Min(MinimumSize.Width,Math.Max(280,work.Width-16)),Math.Min(MinimumSize.Height,Math.Max(220,work.Height-16)));
        if(Width>work.Width-16)Width=Math.Max(280,work.Width-16);
        if(Height>work.Height-16)Height=Math.Max(220,work.Height-16);
        WrapLabels();if(setupStyle&&!SystemInformation.HighContrast)RoundPanel(scroll,12);
    }
    protected override void Dispose(bool disposing){
        base.Dispose(disposing);
        if(disposing){setupLabelFont.Dispose();titleFont.Dispose();uiFont.Dispose();setupBrandImage?.Dispose();ownedIcon?.Dispose();}
    }
    static bool EnvValueValid(string value)=>value.Length>0&&value==value.Trim()&&!value.Any(char.IsControl)&&value[0]!='"'&&value[^1]!='"'&&value[0]!='\''&&value[^1]!='\'';
    static string? LoginError(string username,string password,string confirmation){
        if(!EnvValueValid(username)||username.Contains(':')||username.Length>128)return "请输入有效账号（不含冒号、首尾空格或引号，最多128字符）。";
        int passwordLength=0;foreach(var rune in password.EnumerateRunes())passwordLength++;
        if(!EnvValueValid(password)||passwordLength<12||password.Length>512)return "密码至少12个字符，不能含控制字符、首尾空格或首尾引号。";
        if(password!=confirmation)return "两次输入的密码不一致。";
        return null;
    }
    public static NativeDialog SetupLogin(Form? owner){
        var d=new NativeDialog(owner,"首次启动 · 创建管理员账号","设置本地管理控制台的登录凭据，完成后启动 IP Sync 后台服务。","创建并启动","取消",480,autoClose:false,setupStyle:true);
        d.Username=d.Field("登录账号","admin",false,false,false);
        d.Input=d.Field("登录密码","",true,false,false);
        d.Confirmation=d.Field("确认密码","",true,false,false);
        d.Input.PlaceholderText="至少 12 个字符";d.Confirmation.PlaceholderText="再次输入登录密码";
        d.Note("初始账号密码保存在本机 .env 文件，之后可通过托盘管理。");
        d.Primary.Click+=(_,_)=>{
            var error=LoginError(d.Username.Text,d.Input.Text,d.Confirmation.Text);
            if(error!=null){d.SetHint(error,true);return;}
            d.DialogResult=DialogResult.OK;
        };
        d.AcceptButton=d.Primary;
        d.Shown+=(_,_)=>{d.Input.Focus();};
        return d;
    }
    public static NativeDialog Credentials(Form? owner,string username,string password){
        var d=new NativeDialog(owner,"查看账号密码","以下是本地后端尚未修改的初始登录信息。登录后可在账号管理中修改。","关闭",null,410);
        d.Username=d.Field("登录账号",username,false,true,true);
        d.Input=d.Field("登录密码",password,true,true,true);
        d.Note("初始密码默认隐藏，可显示或复制。修改后的密码只保存哈希，不可从文件还原。");
        return d;
    }
    public static NativeDialog Token(Form? owner,string original){
        var d=new NativeDialog(owner,"GitHub 更新令牌","公开仓库通常无需令牌。遇到 GitHub API 限流时，可配置只读令牌用于检查和下载更新。","保存设置","取消",350,autoClose:false);
        var input=d.Field("访问令牌（选填）",original,true,false,false);
        d.Input=input;input.PlaceholderText="粘贴 GitHub Token，留空使用公开访问";
        d.Note("权限建议：Contents（内容）只读。令牌保存在本机程序目录，请勿分享。清空后保存可恢复公开访问。");
        d.SetHint(original.Length>0?"当前已配置令牌 · 默认隐藏":"当前未配置令牌 · 使用公开访问");
        input.TextChanged+=(_,_)=>d.SetHint(input.Text.Trim().Length==0?"保存后将使用公开访问":input.Text.Trim()==original?"当前令牌未修改":"令牌已修改，保存后生效");
        d.AcceptButton=d.Primary;
        d.Shown+=(_,_)=>{input.Focus();input.SelectionStart=input.TextLength;input.SelectionLength=0;};
        return d;
    }
    public static bool Confirm(Form? owner,string title,string text,string primary,string? detail=null){
        using var d=new NativeDialog(owner,title,text,primary,"取消",detail==null?225:330);
        if(detail!=null)d.Detail(detail);
        return d.Open(owner)==DialogResult.OK;
    }
    public static void Notice(Form? owner,string title,string text,string? detail=null,bool error=false){
        using var d=new NativeDialog(owner,title,text,"我知道了",null,detail==null?225:340,error);
        if(detail!=null)d.Detail(detail);
        d.Open(owner);
    }
    // Run only in the manually triggered Windows build, using synthetic credentials.
    public static int SmokeTest(){
        try{
            using var login=Credentials(null,"admin","synthetic-test-password");
            using var setup=SetupLogin(null);
            using var token=Token(null,"synthetic-token");
            using var confirm=new NativeDialog(null,"首次后端授权","确认信任此后端后继续。","信任并连接","取消",330);
            confirm.Detail("https://example.invalid");
            using var error=new NativeDialog(null,"启动失败","请检查运行环境。","我知道了",null,340,true);
            error.Detail(new string('x',600));
            foreach(var d in new[]{login,setup,token,confirm,error}){
                d.Show();d.PerformLayout();Application.DoEvents();
                var client=d.ClientRectangle;
                var b=d.RectangleToClient(d.Primary.RectangleToScreen(d.Primary.ClientRectangle));
                if(b.Width<70||b.Height<24||!client.Contains(b))throw new InvalidOperationException("Dialog action bounds: "+d.Text);
                if(d.body.Width<=0||d.scroll.Height<=0||d.actions.Height<d.Primary.Height)throw new InvalidOperationException("Dialog body bounds: "+d.Text);
                if(d.Input!=null&&(!d.Input.UseSystemPasswordChar||d.Input.Width<80))throw new InvalidOperationException("Credential input layout: "+d.Text);
                if(d.setupStyle){
                    if(d.Username==null||d.Confirmation==null||!d.Confirmation.UseSystemPasswordChar||d.body.Controls.OfType<Panel>().Count(x=>x.Name=="SetupInputFrame")!=3)throw new InvalidOperationException("Setup field layout");
                    foreach(var field in new[]{d.Username!,d.Input!,d.Confirmation!})if(field.BorderStyle!=BorderStyle.None||field.Width<80||(field.Parent?.Parent?.Height??0)<34)throw new InvalidOperationException("Setup field geometry");
                    var reveal=d.Input!.Parent!.Controls.OfType<Button>().Single();
                    reveal.PerformClick();if(d.Input.UseSystemPasswordChar||reveal.Text!="隐藏"||!d.Confirmation!.UseSystemPasswordChar)throw new InvalidOperationException("Setup password reveal");
                    reveal.PerformClick();if(!d.Input.UseSystemPasswordChar||reveal.Text!="显示")throw new InvalidOperationException("Setup password masking");
                }
                var prior=d.ClientSize;d.ClientSize=new Size(Math.Min(prior.Width+40,Screen.FromControl(d).WorkingArea.Width-30),Math.Min(prior.Height+30,Screen.FromControl(d).WorkingArea.Height-60));d.PerformLayout();Application.DoEvents();
                if(d.FormBorderStyle!=FormBorderStyle.Sizable||d.scroll.Height<=0)throw new InvalidOperationException("Dialog resize: "+d.Text);
                d.Hide();
            }
            if(confirm.AcceptButton!=confirm.CancelButton||!login.Input!.ReadOnly||token.Input!.ReadOnly||setup.Input!.ReadOnly||setup.Input.Text.Length!=0||setup.Confirmation!.Text.Length!=0)return 1;
            if(LoginError("admin","test-password-long","test-password-long")!=null||LoginError("admin","short","short")==null||LoginError("admin","test-password-long","different")==null)return 1;
            return 0;
        }catch{return 1;}
    }
}
