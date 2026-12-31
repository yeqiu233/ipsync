'use strict';
// Spacing settings are independent of business configuration and window geometry.
const spacingIntegerFields=new Set(['moduleWidth','moduleColumns','cardColumns','rankColumns']);
const spacingFields={top:['页面顶部边距',0,32,8],left:['页面左侧边距',0,32,8],right:['页面右侧边距',0,32,8],bottom:['页面底部边距',0,32,4],navGap:['导航栏与内容间距',0,32,6],moduleGap:['模块间距',0,32,6],cardX:['卡片横向间距',0,32,6],cardY:['卡片纵向间距',0,32,6],rowGap:['数据行间距',0,24,4],cardPadding:['卡片内部留白基准',0,32,8],rowPadding:['数据行上下内边距',0,24,5],toolbarGap:['工具栏控件间距',0,32,6],fieldGap:['表单字段间距',0,32,8],menuGap:['菜单项间距',0,24,4],menuHeight:['菜单最小高度',28,64,36],navWidth:['侧边栏宽度',150,300,218]};
// Module geometry shares the same inheritance and snapshot contract as spacing.
const moduleFields={
 moduleWidth:['模块宽度',40,100,100,'%'],
 moduleMinHeight:['模块最小高度',0,800,0,'px'],
 moduleColumns:['状态模块排列列数',0,2,0,'列'],
 cardColumns:['卡片排列列数',0,6,0,'列'],
 cardMinWidth:['卡片最小宽度',0,800,0,'px'],
 cardMinHeight:['卡片最小高度限制',0,500,0,'px'],
 cardHeight:['卡片实际高度',0,2400,0,'px'],
 rowMinHeight:['数据行最小高度',0,180,0,'px'],
 workHeight:['工作区目标高度',0,1200,0,'px'],
 rankColumns:['国家分布列数',0,4,0,'列'],
 modulePadX:['模块框架左右内边距',0,64,0,'px'],modulePadY:['模块框架上下内边距',0,64,0,'px'],moduleRadius:['模块框架圆角',0,32,10,'px'],moduleBorderWidth:['模块框架边框粗细',0,6,1,'px'],
 headingMinHeight:['标题栏最小高度',0,180,0,'px'],headingPadX:['标题栏左右内边距',0,48,10,'px'],headingPadY:['标题栏上下内边距',0,32,5,'px'],headingTitleSize:['标题文字字号',8,32,15,'px'],headingDescSize:['说明文字字号',8,22,11,'px'],headingDescGap:['标题与说明文字间距',0,20,2,'px'],headingActionHeight:['标题操作按钮高度',18,64,30,'px'],headingActionPadX:['标题操作按钮左右内边距',0,28,9,'px'],headingActionGap:['标题栏元素间距',0,32,6,'px'],headingActionFontSize:['标题操作按钮字号',8,24,11,'px'],headingBadgeFontSize:['标题数量标记字号',8,20,11,'px'],headingBadgePadX:['标题数量标记左右内边距',0,20,8,'px'],headingBadgePadY:['标题数量标记上下内边距',0,12,2,'px'],
 cardPaddingX:['卡片左右内边距',0,64,12,'px'],cardPaddingY:['卡片上下内边距',0,64,10,'px'],cardRadius:['卡片圆角',0,32,9,'px'],cardBorderWidth:['卡片边框粗细',0,6,1,'px'],
 tableHeadHeight:['表格标题栏高度',0,120,28,'px'],tableHeadPadX:['表格标题栏左右内边距',0,40,10,'px'],tableHeadPadY:['表格标题栏上下内边距',0,32,5,'px'],tableHeadFontSize:['表格标题文字字号',8,24,11,'px'],
 rowPadX:['数据行左右内边距',0,48,12,'px'],rowPadY:['数据行上下内边距',0,32,8,'px'],rowRadius:['数据行圆角',0,32,9,'px'],rowBorderWidth:['数据行边框粗细',0,6,1,'px'],rowTitleSize:['数据行主标题字号',8,24,13,'px'],rowDescSize:['数据行说明文字字号',8,22,11,'px'],rowMetricSize:['数据行指标数字字号',8,32,14,'px'],rowIconSize:['数据行图标尺寸',0,72,34,'px'],rowActionHeight:['数据行操作按钮高度',18,60,30,'px'],rowActionPadX:['数据行操作按钮左右内边距',0,24,8,'px'],rowActionGap:['数据行操作按钮间距',0,24,5,'px'],
 taskCardMinHeight:['任务卡片最小高度',0,900,0,'px'],taskCardRadius:['任务卡片圆角',0,32,10,'px'],taskCardBorderWidth:['任务卡片边框粗细',0,6,1,'px'],taskHeadMinHeight:['任务卡片标题区最小高度',0,180,0,'px'],taskHeadPadX:['任务卡片标题区左右内边距',0,64,14,'px'],taskHeadPadY:['任务卡片标题区上下内边距',0,48,10,'px'],taskHeadTitleSize:['任务卡片标题字号',8,28,14,'px'],taskHeadDescSize:['任务卡片说明字号',8,22,11,'px'],taskHeadActionHeight:['任务卡片操作按钮高度',18,64,30,'px'],taskHeadActionGap:['任务卡片操作按钮间距',0,24,6,'px'],taskBodyPadX:['任务卡片内容区左右内边距',0,64,14,'px'],taskBodyPadY:['任务卡片内容区上下内边距',0,64,12,'px'],taskFooterPadX:['任务卡片底栏左右内边距',0,64,12,'px'],taskFooterPadY:['任务卡片底栏上下内边距',0,48,8,'px'],taskInfoGap:['任务卡片信息项间距',0,24,6,'px'],taskInfoLabelSize:['任务卡片信息标签字号',8,20,10,'px'],taskInfoValueSize:['任务卡片信息内容字号',8,24,12,'px'],taskRunGap:['任务卡片状态间距',0,24,6,'px'],taskStatusSize:['任务卡片运行状态字号',8,20,11,'px'],taskMetricGap:['任务卡片指标间距',0,24,6,'px'],taskMetricLabelSize:['任务卡片指标标签字号',8,20,10,'px'],taskMetricValueSize:['任务卡片指标数值字号',8,28,14,'px'],taskFooterActionHeight:['任务卡片底栏按钮高度',18,64,30,'px'],taskFooterActionPadX:['任务卡片底栏按钮左右内边距',0,28,9,'px'],taskFooterActionGap:['任务卡片底栏按钮间距',0,24,6,'px'],taskFooterActionFontSize:['任务卡片底栏按钮字号',8,24,11,'px']
};
const spacingIntegratedFields={"navBarHeight":["一级导航最小高度",0,120,38],"navBarPadX":["一级导航左右内边距",0,48,8],"navBarPadY":["一级导航上下内边距",0,32,4],"navButtonHeight":["导航按钮高度",0,80,28],"navButtonPadX":["导航按钮左右内边距",0,48,9],"navButtonPadY":["导航按钮上下内边距",0,32,3],"navButtonSize":["导航按钮字号",8,24,12],"navButtonLineHeight":["导航按钮文字行高",0,48,20],"subnavPadX":["二级导航左右内边距",0,48,8],"subnavPadY":["二级导航上下内边距",0,32,5],"subnavButtonMinWidth":["二级导航按钮最小宽度",0,240,76],"emptyPadX":["空任务提示左右内边距",0,64,12],"emptyPadY":["空任务提示上下内边距",0,64,8],"storagePadX":["存储导航左右内边距",0,64,8],"storagePadY":["存储导航上下内边距",0,64,5],"storageGap":["存储连接间距",0,32,4],"storageGroupGap":["存储分组间距",0,32,5],"storageButtonHeight":["存储连接控件高度",0,80,28],"storageButtonPadX":["存储连接按钮左右内边距",0,48,9],"storageSelectPadX":["存储下拉框左右内边距",0,48,7],"storageButtonPadY":["存储控件上下内边距",0,32,3],"storageButtonSize":["存储控件字号",8,24,12],"storageButtonLineHeight":["存储控件文字行高",0,48,20],"storageIconSize":["存储连接图标尺寸",0,48,14],"dockHeight":["底部窗口栏最小高度",0,120,44],"dockPadX":["底部窗口栏左右内边距",0,48,8],"dockPadY":["底部窗口栏上下内边距",0,32,3],"dockGap":["底部窗口栏控件间距",0,32,8],"dockLabelInset":["窗口文字额外左间距",0,32,2],"dockTabsHeight":["窗口标签区最小高度",0,100,38],"dockTabsPadX":["窗口标签区左右内边距",0,32,1],"dockTabsPadY":["窗口标签区上下内边距",0,32,2],"dockTabHeight":["窗口标签最小高度",0,100,34],"dockTabPadX":["窗口标签左右内边距",0,48,10],"dockTabPadY":["窗口标签上下内边距",0,32,5],"dockTabLineHeight":["窗口标签文字行高",0,48,20],"toolbarControlHeight":["数据来源控件高度",0,80,34],"toolbarSourceMinWidth":["数据来源最小宽度",0,800,160],"toolbarPeriodInset":["统计周期分组左间距",0,48,6],"taskPageCount":["任务每页数量",1,30,8,"条"],"overviewPageCount":["概览每页任务数量",1,20,5,"条"],"rankRowCount":["国家分布每列行数",1,30,10,"行"],"taskAutoMinHeight":["自动任务行高下限",0,300,72]};
Object.assign(spacingIntegratedFields,{"storagePickerWidth":["连接选择框默认宽度",260,1600,360],"storagePickerHeight":["连接选择框默认高度上限",180,1400,440],"storagePickerRadius":["连接选择框圆角",0,32,11],"storagePickerRowHeight":["连接列表行最小高度",0,100,36],"storagePickerSearchHeight":["连接搜索框最小高度",0,80,34],"storagePickerFooterHeight":["连接选择框底栏最小高度",0,80,26]});
Object.assign(spacingIntegratedFields,{"tableRowMode":["表格行高模式",0,1,1,""],"tableRowFixedHeight":["数据行固定高度",0,180,36,"px"],"tableRowMaxHeight":["数据行最大高度",0,180,0,"px"],"tableRowFontSize":["数据行内容字号",8,24,12,"px"]});
Object.assign(moduleFields,spacingIntegratedFields);
Object.assign(spacingFields,moduleFields);
for(const [field,definition] of Object.entries(spacingFields))if(!['navWidth','moduleWidth'].includes(field)&&!field.endsWith('Size'))definition[1]=0;
spacingFields.storagePickerWidth[1]=260;spacingFields.storagePickerHeight[1]=180;
spacingFields.tableRowFontSize[1]=8;spacingIntegerFields.add('tableRowMode');
for(const field of ['taskPageCount','overviewPageCount','rankRowCount']){spacingFields[field][1]=1;spacingIntegerFields.add(field);}
const spacingBase=['top','left','right','bottom','navGap','moduleGap','toolbarGap'],spacingCards=['cardX','cardY','cardPadding'],spacingRows=['rowGap','rowPadding'];
const spacingPages={
 global:{label:'全局默认',fields:Object.keys(spacingFields)},
 overview:{label:'系统状态 · 概览',root:'#overview',fields:[...spacingBase,...spacingCards,...spacingRows]},
 overviewMetrics:{label:'　概览 · 指标卡片',parent:'overview',fields:spacingCards},
 overviewSync:{label:'　概览 · 任务管理状态',parent:'overview',fields:[...spacingRows,'cardPadding']},
 overviewDns:{label:'　概览 · DNS 管理状态',parent:'overview',fields:[...spacingRows,'cardPadding']},
 quality:{label:'系统状态 · 优选统计',root:'#overview',fields:[...spacingBase,...spacingCards,'rowGap']},
 qualityMetrics:{label:'　优选统计 · 指标卡片',parent:'quality',fields:spacingCards},
 qualityRank:{label:'　优选统计 · 国家/地区分布',parent:'quality',fields:['cardX','cardPadding','rowGap','rowPadding']},
 qualityToolbar:{label:'　优选统计 · 数据来源工具栏',parent:'quality',fields:['toolbarGap','cardPadding']},
 tasksView:{label:'任务管理',root:'#tasksView',fields:[...spacingBase,...spacingCards,'fieldGap']},
 dnsView:{label:'DNS 管理',root:'#dnsView',fields:[...spacingBase,...spacingCards,'fieldGap']},
 filesView:{label:'文件管理',root:'#filesView',fields:[...spacingBase,'cardPadding','rowPadding']},
 terminalView:{label:'在线终端 · 全部子页',root:'#terminalView',fields:[...spacingBase,...spacingCards,'rowPadding','fieldGap']},
 terminalMain:{label:'　终端 · 会话',parent:'terminalView',root:'#terminalView',fields:[...spacingBase,'cardPadding']},
 terminalHosts:{label:'　终端 · 主机管理',parent:'terminalView',root:'#terminalView',fields:[...spacingBase,'cardPadding','rowPadding']},
 terminalCommands:{label:'　终端 · 快速命令',parent:'terminalView',root:'#terminalView',fields:[...spacingBase,'cardPadding','rowPadding']},
 terminalSettings:{label:'　终端 · 终端配置',parent:'terminalView',root:'#terminalView',fields:[...spacingBase,...spacingCards,'fieldGap']},
 unifiedArchiveView:{label:'万物同源 · 压缩上传',root:'#unifiedView',fields:[...spacingBase,...spacingCards]},
 unifiedOnewayView:{label:'万物同源 · 单向同步',root:'#unifiedView',fields:[...spacingBase,...spacingCards]},
 unifiedTwowayView:{label:'万物同源 · 双向同步',root:'#unifiedView',fields:[...spacingBase,...spacingCards]},
 settings:{label:'高级设置 · 全部子页',root:'#settings',fields:[...spacingBase,...spacingCards,'fieldGap']},
 settingWebdav:{label:'　高级设置 · WebDAV 配置',parent:'settings',root:'#settings',fields:[...spacingBase,...spacingCards,'fieldGap']},
 settingNetdisk:{label:'　高级设置 · 网盘配置',parent:'settings',root:'#settings',fields:[...spacingBase,...spacingCards,'fieldGap']},
 settingGithub:{label:'　高级设置 · GitHub 配置',parent:'settings',root:'#settings',fields:[...spacingBase,...spacingCards,'fieldGap']},
 settingCloudflare:{label:'　高级设置 · CloudFlare 配置',parent:'settings',root:'#settings',fields:[...spacingBase,...spacingCards,'fieldGap']},
 settingMonitor:{label:'　高级设置 · 定时监控配置',parent:'settings',root:'#settings',fields:[...spacingBase,...spacingCards,'fieldGap']},
 settingEditor:{label:'　高级设置 · 编辑器配置',parent:'settings',root:'#settings',fields:[...spacingBase,...spacingCards,'fieldGap']},
 settingLayout:{label:'　高级设置 · 界面布局',parent:'settings',root:'#settings',fields:[...spacingBase,...spacingCards,'fieldGap']},
 settingHelp:{label:'　高级设置 · 帮助设置',parent:'settings',root:'#settings',fields:[...spacingBase,...spacingCards,'fieldGap']},
 settingAdvanced:{label:'　高级设置 · 系统设置',parent:'settings',root:'#settings',fields:[...spacingBase,...spacingCards,'fieldGap']},
 logsView:{label:'运行日志',root:'#logsView',fields:[...spacingBase,'cardPadding','rowPadding']},
 sidebar:{label:'左侧导航栏',fields:['menuGap','menuHeight','navWidth']},
 preset1:{label:'自定义方案 1',fields:Object.keys(spacingFields)},preset2:{label:'自定义方案 2',fields:Object.keys(spacingFields)},preset3:{label:'自定义方案 3',fields:Object.keys(spacingFields)}
};
const moduleBox=['moduleWidth','moduleMinHeight'],moduleCards=['cardColumns','cardMinWidth','cardMinHeight'],moduleTable=['rowMinHeight'],moduleWork=['moduleWidth','workHeight'];
const moduleCardBox=[...moduleBox,...moduleCards];
const moduleFrameFields=['modulePadX','modulePadY','moduleRadius','moduleBorderWidth'];
const headingFields=['headingMinHeight','headingPadX','headingPadY','headingTitleSize','headingDescSize','headingDescGap','headingActionHeight','headingActionPadX','headingActionGap','headingActionFontSize','headingBadgeFontSize','headingBadgePadX','headingBadgePadY'];
const cardDetailFields=['cardPaddingX','cardPaddingY','cardRadius','cardBorderWidth'];
const tableDetailFields=['tableHeadHeight','tableHeadPadX','tableHeadPadY','tableHeadFontSize'];
const rowDetailFields=['rowPadX','rowPadY','rowRadius','rowBorderWidth','rowTitleSize','rowDescSize','rowMetricSize','rowIconSize','rowActionHeight','rowActionPadX','rowActionGap'];
const taskCardFields=['taskCardMinHeight','taskCardRadius','taskCardBorderWidth','taskHeadMinHeight','taskHeadPadX','taskHeadPadY','taskHeadTitleSize','taskHeadDescSize','taskHeadActionHeight','taskHeadActionGap','taskBodyPadX','taskBodyPadY','taskInfoGap','taskInfoLabelSize','taskInfoValueSize','taskRunGap','taskStatusSize','taskMetricGap','taskMetricLabelSize','taskMetricValueSize','taskFooterPadX','taskFooterPadY','taskFooterActionHeight','taskFooterActionPadX','taskFooterActionGap','taskFooterActionFontSize'];
const detailedScopeFields={
 global:[...moduleFrameFields,...headingFields,...cardDetailFields,...tableDetailFields,...rowDetailFields,...taskCardFields],
 overview:moduleFrameFields,overviewMetrics:cardDetailFields,overviewSync:[...moduleFrameFields,...headingFields,...tableDetailFields,...rowDetailFields],overviewDns:[...moduleFrameFields,...headingFields,...tableDetailFields,...rowDetailFields],
 quality:[...moduleFrameFields,...headingFields,...cardDetailFields,...tableDetailFields,...rowDetailFields],qualityMetrics:cardDetailFields,qualityRank:[...cardDetailFields,...rowDetailFields],qualityToolbar:[...moduleFrameFields,...headingFields],
 tasksView:[...moduleFrameFields,...headingFields,...cardDetailFields,...taskCardFields],dnsView:[...moduleFrameFields,...headingFields,...cardDetailFields,...taskCardFields],
 filesView:[...moduleFrameFields,...headingFields,...cardDetailFields,...tableDetailFields,...rowDetailFields],terminalView:[...moduleFrameFields,...headingFields,...cardDetailFields,...tableDetailFields,...rowDetailFields],terminalMain:[...moduleFrameFields,...headingFields],terminalHosts:[...moduleFrameFields,...headingFields,...cardDetailFields,...tableDetailFields,...rowDetailFields],terminalCommands:[...moduleFrameFields,...headingFields,...cardDetailFields,...tableDetailFields,...rowDetailFields],terminalSettings:[...moduleFrameFields,...headingFields,...cardDetailFields],
 unifiedArchiveView:[...moduleFrameFields,...headingFields,...cardDetailFields],unifiedOnewayView:[...moduleFrameFields,...headingFields,...cardDetailFields],unifiedTwowayView:[...moduleFrameFields,...headingFields,...cardDetailFields],
 settings:[...moduleFrameFields,...headingFields,...cardDetailFields],settingWebdav:[...moduleFrameFields,...headingFields,...cardDetailFields],settingNetdisk:[...moduleFrameFields,...headingFields,...cardDetailFields],settingGithub:[...moduleFrameFields,...headingFields,...cardDetailFields],settingCloudflare:[...moduleFrameFields,...headingFields,...cardDetailFields],settingMonitor:[...moduleFrameFields,...headingFields,...cardDetailFields],settingEditor:[...moduleFrameFields,...headingFields,...cardDetailFields],settingLayout:[...moduleFrameFields,...headingFields,...cardDetailFields],settingHelp:[...moduleFrameFields,...headingFields,...cardDetailFields],settingAdvanced:[...moduleFrameFields,...headingFields,...cardDetailFields],logsView:[...moduleFrameFields,...headingFields,...cardDetailFields,...tableDetailFields,...rowDetailFields]
};
for(const [scope,fields] of Object.entries(detailedScopeFields))spacingPages[scope].fields=[...new Set([...spacingPages[scope].fields,...fields])];
spacingPages.global.label='基础默认参数';
const moduleScopeFields={
 overview:[...moduleCardBox,...moduleTable,'moduleColumns'],
 overviewMetrics:moduleCardBox,overviewSync:[...moduleBox,...moduleTable],overviewDns:[...moduleBox,...moduleTable],
 quality:[...moduleCardBox,...moduleTable,'workHeight','rankColumns'],
 qualityMetrics:moduleCardBox,qualityRank:[...moduleWork,...moduleTable,'rankColumns'],qualityToolbar:moduleBox,
 tasksView:[...moduleCardBox,'cardHeight'],dnsView:[...moduleCardBox,'cardHeight'],filesView:[...moduleWork,...moduleTable],
 terminalView:[...moduleWork,...moduleCards,...moduleTable],terminalMain:moduleWork,terminalHosts:[...moduleWork,...moduleTable],terminalCommands:[...moduleWork,...moduleTable],terminalSettings:[...moduleWork,...moduleCards],
 unifiedArchiveView:moduleCardBox,unifiedOnewayView:moduleCardBox,unifiedTwowayView:moduleCardBox,
 settings:moduleCardBox,settingWebdav:moduleCardBox,settingNetdisk:moduleCardBox,settingGithub:moduleCardBox,settingCloudflare:moduleCardBox,settingMonitor:moduleCardBox,settingEditor:moduleCardBox,settingAdvanced:moduleCardBox,settingLayout:moduleBox,settingHelp:moduleBox,
 logsView:[...moduleWork,...moduleTable]
};
for(const [scope,fields] of Object.entries(moduleScopeFields))spacingPages[scope].fields=[...new Set([...spacingPages[scope].fields,...fields])];
const spacingIntegratedScopes={"overview":["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth","overviewPageCount"],"quality":["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth","rankRowCount"],"tasksView":["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth","emptyPadX","emptyPadY","taskPageCount","taskAutoMinHeight"],"dnsView":["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth","emptyPadX","emptyPadY","taskPageCount","taskAutoMinHeight"],"filesView":["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth","storagePadX","storagePadY","storageGap","storageGroupGap","storageButtonHeight","storageButtonPadX","storageSelectPadX","storageButtonPadY","storageButtonSize","storageButtonLineHeight","storageIconSize","dockHeight","dockPadX","dockPadY","dockGap","dockLabelInset","dockTabsHeight","dockTabsPadX","dockTabsPadY","dockTabHeight","dockTabPadX","dockTabPadY","dockTabLineHeight"],"terminalView":["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth"],"terminalMain":["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth"],"terminalHosts":["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth"],"terminalCommands":["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth"],"terminalSettings":["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth"],"unifiedArchiveView":["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth","emptyPadX","emptyPadY","taskPageCount","taskAutoMinHeight"],"unifiedOnewayView":["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth","emptyPadX","emptyPadY","taskPageCount","taskAutoMinHeight"],"unifiedTwowayView":["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth","emptyPadX","emptyPadY","taskPageCount","taskAutoMinHeight"],"settings":["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth"],"settingWebdav":["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth"],"settingGithub":["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth"],"settingCloudflare":["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth"],"settingMonitor":["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth"],"settingEditor":["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth"],"settingLayout":["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth"],"settingHelp":["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth"],"settingAdvanced":["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth"],"logsView":["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth"],"overviewSync":["emptyPadX","emptyPadY","overviewPageCount"],"overviewDns":["emptyPadX","emptyPadY","overviewPageCount"],"qualityToolbar":["toolbarControlHeight","toolbarSourceMinWidth","toolbarPeriodInset"],"qualityRank":["rankRowCount"],"global":["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth","emptyPadX","emptyPadY","storagePadX","storagePadY","storageGap","storageGroupGap","storageButtonHeight","storageButtonPadX","storageSelectPadX","storageButtonPadY","storageButtonSize","storageButtonLineHeight","storageIconSize","dockHeight","dockPadX","dockPadY","dockGap","dockLabelInset","dockTabsHeight","dockTabsPadX","dockTabsPadY","dockTabHeight","dockTabPadX","dockTabPadY","dockTabLineHeight","toolbarControlHeight","toolbarSourceMinWidth","toolbarPeriodInset","taskPageCount","overviewPageCount","rankRowCount","taskAutoMinHeight"],"preset1":["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth","emptyPadX","emptyPadY","storagePadX","storagePadY","storageGap","storageGroupGap","storageButtonHeight","storageButtonPadX","storageSelectPadX","storageButtonPadY","storageButtonSize","storageButtonLineHeight","storageIconSize","dockHeight","dockPadX","dockPadY","dockGap","dockLabelInset","dockTabsHeight","dockTabsPadX","dockTabsPadY","dockTabHeight","dockTabPadX","dockTabPadY","dockTabLineHeight","toolbarControlHeight","toolbarSourceMinWidth","toolbarPeriodInset","taskPageCount","overviewPageCount","rankRowCount","taskAutoMinHeight"],"preset2":["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth","emptyPadX","emptyPadY","storagePadX","storagePadY","storageGap","storageGroupGap","storageButtonHeight","storageButtonPadX","storageSelectPadX","storageButtonPadY","storageButtonSize","storageButtonLineHeight","storageIconSize","dockHeight","dockPadX","dockPadY","dockGap","dockLabelInset","dockTabsHeight","dockTabsPadX","dockTabsPadY","dockTabHeight","dockTabPadX","dockTabPadY","dockTabLineHeight","toolbarControlHeight","toolbarSourceMinWidth","toolbarPeriodInset","taskPageCount","overviewPageCount","rankRowCount","taskAutoMinHeight"],"preset3":["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth","emptyPadX","emptyPadY","storagePadX","storagePadY","storageGap","storageGroupGap","storageButtonHeight","storageButtonPadX","storageSelectPadX","storageButtonPadY","storageButtonSize","storageButtonLineHeight","storageIconSize","dockHeight","dockPadX","dockPadY","dockGap","dockLabelInset","dockTabsHeight","dockTabsPadX","dockTabsPadY","dockTabHeight","dockTabPadX","dockTabPadY","dockTabLineHeight","toolbarControlHeight","toolbarSourceMinWidth","toolbarPeriodInset","taskPageCount","overviewPageCount","rankRowCount","taskAutoMinHeight"]};
spacingIntegratedScopes.settingNetdisk=[...spacingIntegratedScopes.settingWebdav];
for(const scope of ['filesView','global','preset1','preset2','preset3'])spacingIntegratedScopes[scope].push(...["storagePickerWidth","storagePickerHeight","storagePickerRadius","storagePickerRowHeight","storagePickerSearchHeight","storagePickerFooterHeight"]);
for(const scope of ["filesView","terminalHosts","terminalCommands","logsView","quality","terminalView","global","preset1","preset2","preset3"])spacingIntegratedScopes[scope]=[...(spacingIntegratedScopes[scope]||[]),...["tableRowMode","tableRowFixedHeight","tableRowMaxHeight","tableRowFontSize"]];
for(const [scope,fields] of Object.entries(spacingIntegratedScopes))spacingPages[scope].fields=[...new Set([...spacingPages[scope].fields,...fields])];
// Current file tools and media windows use independent device-aware controls.
const spacingExtraFields={
 fileToolPadding:['内容区内边距',0,32,8,'px'],fileToolGap:['工具与内容间距',0,32,6,'px'],
 fileListHeight:['列表行最小高度',20,100,34,'px'],fileListFontSize:['列表文字字号',8,24,13,'px'],fileListRadius:['列表圆角',0,24,8,'px'],
 playerButtonHeight:['播放控制按钮高度',20,56,32,'px'],playerButtonGap:['播放控制按钮间距',0,20,4,'px'],playerMenuWidth:['播放列表宽度',150,550,320,'px'],playerMenuRowHeight:['播放列表行高',24,80,34,'px'],playerMenuFontSize:['播放列表字号',8,24,12,'px'],
 terminalFileHeadHeight:['终端文件表头高度',18,72,28,'px'],terminalFileRowHeight:['终端文件行高',20,100,36,'px'],terminalFileFontSize:['终端文件列表字号',8,24,12,'px']
};
Object.assign(moduleFields,spacingExtraFields);Object.assign(spacingFields,spacingExtraFields);
const fileToolFields=['fileToolPadding','fileToolGap','fileListHeight','fileListFontSize','fileListRadius'];
const spacingExtraScopes={
 terminalFiles:{label:'　终端 · 文件列表',root:'#terminalView',parent:'terminalMain',fields:['terminalFileHeadHeight','terminalFileRowHeight','terminalFileFontSize']},
 mediaVideo:{label:'视频播放器',root:'#filesView',fields:['fileToolPadding','fileToolGap','playerButtonHeight','playerButtonGap','playerMenuWidth','playerMenuRowHeight','playerMenuFontSize']},
 mediaAudio:{label:'音乐播放器',root:'#filesView',fields:fileToolFields},
 mediaImage:{label:'图片预览',root:'#filesView',fields:['fileToolPadding','fileToolGap']},
 filesTransfer:{label:'全局传输中心',root:'#filesView',fields:fileToolFields},
 filesRecycle:{label:'文件回收站',root:'#filesView',fields:fileToolFields},
 filesShare:{label:'分享管理',root:'#filesView',fields:fileToolFields},
 filesFavorites:{label:'我的收藏',root:'#filesView',fields:fileToolFields},
 filesTools:{label:'文件搜索、互传与操作',root:'#filesView',fields:['fileToolPadding','fileToolGap']},
 overviewDiagnostics:{label:'主机检查与资源监控',root:'#overview',fields:['fileToolPadding','fileToolGap','fileListHeight','fileListFontSize','fileListRadius']}
};
Object.assign(spacingPages,spacingExtraScopes);
for(const scope of ['global','preset1','preset2','preset3'])spacingPages[scope].fields=[...new Set([...spacingPages[scope].fields,...Object.keys(spacingExtraFields)])];
const spacingExtraTargets={mediaVideo:'.fmVisualDialog.fmMediaDialog',mediaAudio:'.fmAudioQueueDialog',mediaImage:'.fmImageDialog',filesTransfer:'.fmTransferCenterDialog',filesRecycle:'.fmRecycleCenterDialog',filesShare:'.fmShareManagerDialog',filesFavorites:'.fmFavoritesDialog',filesTools:':is(.fmAdvancedSearchDialog,.fmExchangeDialog,.fmArchiveProgressDialog,.fmHashDialog,.fmPropertyDialog,.fmOpenWithDialog)',overviewDiagnostics:':is(.overviewInspectDialog,.resourceMonitorDialog)'};
function spacingExtraCSS(values,device,scope,audit=()=>{}){
 const prefix='body[data-spacing-active]:not(#layoutPriorityA):not(#layoutPriorityB):not(#layoutPriorityC)',root=scope==='terminalFiles'?prefix+':has(#terminalView:not([hidden])) #terminalView .termFileWorkspace':prefix+' '+spacingExtraTargets[scope],rules=[];
 const add=(field,sel,prop,shape)=>{const target=root+sel; audit(scope,field,target,prop);const resolved=spacingResolved(values,device,scope,field);if(resolved.value===null||resolved.builtin)return;const value=resolved.value+'px';rules.push(target+'{'+(shape?shape(value):prop+':'+value+'!important')+'}');};
 if(scope==='terminalFiles'){
  add('terminalFileHeadHeight',' .fmTable th','height',v=>'height:'+v+'!important;min-height:'+v+'!important');
  add('terminalFileRowHeight',' .fmTable tbody tr','height',v=>'height:'+v+'!important;min-height:'+v+'!important');
  add('terminalFileFontSize',' .fmTable td','font-size');
 }else{
  add('fileToolPadding',' > .externalEditorBody','padding');add('fileToolGap',' > .externalEditorBody','gap');add('fileToolGap',' > .externalEditorFoot','gap');
  if(scope==='mediaVideo'){
   add('playerButtonHeight',' .fmVideoBar :is(.fmVideoBarButton,.fmVideoTextButton)','height',v=>'height:'+v+'!important;min-height:'+v+'!important');
   add('playerButtonGap',' .fmVideoBarGroup','gap');
   add('playerMenuWidth',' .fmVideoMenu[data-kind=list]','width',v=>'width:min('+v+',calc(100% - 12px))!important');
   add('playerMenuRowHeight',' .fmVideoMenu[data-kind=list]>.fmVideoPlaylistItem','height',v=>'height:'+v+'!important;min-height:'+v+'!important;max-height:'+v+'!important;line-height:normal!important;white-space:nowrap!important;overflow:hidden!important;text-overflow:ellipsis!important');
   add('playerMenuFontSize',' .fmVideoPlaylistItem','font-size');
  }else if(spacingPages[scope].fields.includes('fileListHeight')){
   const row=scope==='mediaAudio'?' .fmAudioQueueRow':scope==='overviewDiagnostics'?' :is(.oiView tr,.rmProcessRow)':' :is(.fmShareRow,.fmFavoriteRow)';
   add('fileListHeight',row,'min-height',v=>'min-height:'+v+'!important');add('fileListFontSize',row,'font-size');add('fileListFontSize',row+' :is(strong,small,button)','font-size');add('fileListRadius',row,'border-radius');
  }
 }
 return rules.join('\n');
}
function spacingFormat(f,v){
 if(['moduleColumns','cardColumns','rankColumns'].includes(f)&&v===0)return '0（默认列数）';
 if(f==='tableRowMaxHeight'&&v===0)return '0（不限高度）';
 return v+' '+(moduleFields[f]?.[4]||'px');
}
function spacingGridTemplate(count,minWidth,floor,gap,mobile=false,fill=false){
 if(count===null&&minWidth===null)return null;
 const columns=Number.isInteger(count)&&count>0?count:1;
 if(mobile&&columns>1){const width=Math.max(floor,minWidth||0);return 'repeat('+(fill?'auto-fill':'auto-fit')+',minmax(min(100%,max('+width+'px,calc((100% - '+((columns-1)*gap)+'px) / '+columns+'))),1fr))';}
 return 'repeat('+columns+',minmax(0,1fr))';
}
const spacingKey=(device,scope,field)=>'spacing.'+device+'.'+scope+'.'+field;
const spacingGlobalProfileKey=slot=>'spacing.globalPreset.'+slot;
const spacingPageProfileKey=(device,scope,slot)=>'spacing.pagePreset.'+device+'.'+scope+'.'+slot;
const spacingObject=v=>v!==null&&typeof v==='object'&&!Array.isArray(v);
function spacingProfileNameValid(value){return typeof value==='string'&&value.length>0&&value.length<=24&&value===value.trim()&&!/[\x00-\x1f\x7f]/.test(value);}
const spacingIsPage=scope=>Object.hasOwn(spacingPages,scope)&&!scope.startsWith('preset');
function spacingScalarValid(key,value,activeOnly=false){
 const m=/^spacing\.(desktop|mobile)\.([A-Za-z0-9]+)\.([A-Za-z0-9]+)$/.exec(key);
 if(!m||!Object.hasOwn(spacingPages,m[2])||activeOnly&&!spacingIsPage(m[2])||!Object.hasOwn(spacingFields,m[3])||!spacingPages[m[2]].fields.includes(m[3]))return false;
 const [,lo,hi]=spacingFields[m[3]],integer=spacingIntegerFields.has(m[3]);
 const validNumber=integer?Number.isInteger(value):Number.isFinite(value)&&Math.abs(value*10-Math.round(value*10))<1e-7;
 return value===null||(validNumber&&value>=lo&&value<=hi);
}
function spacingValid(key,value){
 if(key==='spacing.schemaVersion')return value===null||value===2||value===3||value===4||value===5;
 if(/^spacing\.globalPreset\.[123]$/.test(key))return value===null||(spacingObject(value)&&Object.keys(value).length<=4097&&(!Object.hasOwn(value,'name')||spacingProfileNameValid(value.name))&&Object.entries(value).filter(([k])=>k!=='name').length<=4096&&Object.entries(value).filter(([k])=>k!=='name').every(([k,v])=>v!==null&&spacingScalarValid(k,v,true)));
 const page=/^spacing\.pagePreset\.(desktop|mobile)\.([A-Za-z0-9]+)\.([123])$/.exec(key);
 if(page){
  const [,device,scope]=page;
  return spacingIsPage(scope)&&(value===null||(spacingObject(value)&&(!Object.hasOwn(value,'name')||spacingProfileNameValid(value.name))&&Object.entries(value).filter(([f])=>f!=='name').length<=spacingPages[scope].fields.length&&Object.entries(value).filter(([f])=>f!=='name').every(([f,v])=>spacingPages[scope].fields.includes(f)&&v!==null&&spacingScalarValid(spacingKey(device,scope,f),v,true))));
 }
 return spacingScalarValid(key,value);
}
// Built-in profiles are immutable templates; custom snapshots retain their existing storage keys.
const spacingBuiltins={
 compact:{label:'紧凑布局',description:'高信息密度 · 减少留白',desktop:[4,4,4,6,2,3,36,32,218,3,300,72],mobile:[4,4,4,6,2,3,40,36,218,1,300,65]},
 standard:{label:'标准布局',description:'均衡实用 · 日常办公',desktop:[8,8,8,10,4,5,48,38,218,2,350,88],mobile:[8,8,8,10,4,5,48,40,218,1,320,77]},
 relaxed:{label:'舒适布局',description:'充足留白 · 阅读舒适',desktop:[16,14,12,16,8,8,60,44,250,1,420,108],mobile:[12,12,10,12,6,7,56,44,230,1,350,95]}
};
function spacingBuiltinSnapshot(mode){
 if(!Object.hasOwn(spacingBuiltins,mode))throw Error('未知内置布局');
 const snapshot={};
 for(const device of ['desktop','mobile']){
  const [edge,gap,card,padding,row,rowPadding,rowHeight,menuHeight,navWidth,taskCols,taskWidth,metricHeight]=spacingBuiltins[mode][device];
  const put=(scope,fields)=>{for(const [f,v] of Object.entries(fields)){const key=spacingKey(device,scope,f);if(!spacingScalarValid(key,v,true))throw Error('内置布局参数无效 '+key);snapshot[key]=v;}};
  put('global',{top:edge,left:edge,right:edge,bottom:edge,navGap:gap,moduleGap:gap,cardX:card,cardY:card,cardPadding:padding,rowGap:row,rowPadding,toolbarGap:gap,fieldGap:gap,menuGap:row,menuHeight,navWidth,rowMinHeight:rowHeight,
   moduleWidth:100,moduleMinHeight:0,moduleColumns:1,cardColumns:1,cardMinWidth:0,cardMinHeight:0,cardHeight:0,workHeight:0,rankColumns:2,
   modulePadX:0,modulePadY:0,moduleRadius:10,moduleBorderWidth:1,
   headingMinHeight:0,headingPadX:10,headingPadY:5,headingTitleSize:15,headingDescSize:11,headingDescGap:2,headingActionHeight:30,headingActionPadX:9,headingActionGap:6,headingActionFontSize:11,headingBadgeFontSize:11,headingBadgePadX:8,headingBadgePadY:2,
   cardPaddingX:12,cardPaddingY:10,cardRadius:9,cardBorderWidth:1,
   tableHeadHeight:28,tableHeadPadX:10,tableHeadPadY:5,tableHeadFontSize:11,
   rowPadX:12,rowPadY:8,rowRadius:9,rowBorderWidth:1,rowTitleSize:13,rowDescSize:11,rowMetricSize:14,rowIconSize:34,rowActionHeight:30,rowActionPadX:8,rowActionGap:5,
   taskCardMinHeight:0,taskCardRadius:10,taskCardBorderWidth:1,taskHeadMinHeight:0,taskHeadPadX:14,taskHeadPadY:10,taskHeadTitleSize:14,taskHeadDescSize:11,taskHeadActionHeight:30,taskHeadActionGap:6,taskBodyPadX:14,taskBodyPadY:12,taskInfoGap:6,taskInfoLabelSize:10,taskInfoValueSize:12,taskRunGap:6,taskStatusSize:11,taskMetricGap:6,taskMetricLabelSize:10,taskMetricValueSize:14,taskFooterPadX:12,taskFooterPadY:8,taskFooterActionHeight:30,taskFooterActionPadX:9,taskFooterActionGap:6,taskFooterActionFontSize:11});
  put('global',Object.fromEntries(Object.entries(spacingIntegratedFields).map(([field,definition])=>[field,definition[3]])));
  for(const scope of ["filesView","terminalHosts","terminalCommands","logsView","quality"])put(scope,{rowMinHeight:device==='mobile'?36:32,rowPadY:mode==='compact'?3:rowPadding,rowPadX:8,rowActionHeight:device==='mobile'?30:26,rowActionPadX:7,rowActionGap:4,tableRowFixedHeight:mode==='compact'?36:rowHeight,tableRowMaxHeight:mode==='relaxed'?64:0});
  if(device==='mobile')put('global',{taskPageCount:6});
  if(device==='desktop'&&mode==='compact'){put('overview',{bottom:3});put('quality',{bottom:3});}
  put('overviewMetrics',{cardColumns:device==='mobile'?2:mode==='relaxed'?3:4,cardMinHeight:metricHeight});
  put('qualityMetrics',{cardColumns:3,cardMinHeight:metricHeight,...(device==='mobile'?{cardPaddingX:6,cardPaddingY:6}:{})});
  if(device==='desktop'&&mode==='compact')put('qualityToolbar',{modulePadX:8,modulePadY:4,toolbarGap:6});
  if(device==='desktop')put('filesView',{headingMinHeight:mode==='compact'?32:42,headingPadY:mode==='compact'?2:0,headingActionHeight:mode==='compact'?26:28});
  put('qualityRank',{rankColumns:device==='mobile'?1:2,rowMinHeight:Math.max(device==='mobile'?46:54,rowHeight)});
  for(const scope of ['unifiedArchiveView','unifiedOnewayView','unifiedTwowayView']){
   put(scope,{cardColumns:1,cardMinWidth:0,cardY:mode==='relaxed'?8:5,cardPaddingX:0,cardPaddingY:0,modulePadX:0,modulePadY:0,moduleBorderWidth:0});
   if(mode==='compact')put(scope,{bottom:3,cardY:5});
  }
  for(const scope of ['tasksView','dnsView']){
   put(scope,{cardColumns:1,cardMinWidth:0});
   if(device==='desktop'&&mode==='compact')put(scope,{bottom:3,cardY:4,fieldGap:4,taskHeadPadX:10,taskHeadPadY:5,taskHeadActionHeight:26,taskHeadActionGap:4,taskBodyPadX:8,taskBodyPadY:5,taskInfoGap:4,taskRunGap:4,taskMetricGap:4,taskFooterPadX:8,taskFooterPadY:5,taskFooterActionHeight:28,taskFooterActionGap:4});
   if(device==='mobile'&&mode==='compact')put(scope,{bottom:3,cardY:5,fieldGap:5,taskHeadPadX:8,taskHeadPadY:5,taskHeadActionHeight:30,taskHeadActionGap:4,taskBodyPadX:8,taskBodyPadY:5,taskInfoGap:4,taskRunGap:4,taskMetricGap:3,taskFooterPadX:8,taskFooterPadY:5,taskFooterActionHeight:32,taskFooterActionPadX:5,taskFooterActionGap:4});
  }
  for(const scope of ['settingWebdav','settingGithub','settingCloudflare','settingMonitor','settingEditor','terminalSettings'])put(scope,{cardColumns:device==='mobile'?1:mode==='relaxed'?1:2,cardMinWidth:device==='mobile'?265:mode==='compact'?265:300});
  if(device==='mobile'&&mode==='compact')for(const scope of ['settingWebdav','settingGithub','settingCloudflare','settingMonitor','settingEditor','settingAdvanced','settingLayout','settingHelp','terminalSettings'])put(scope,{cardPadding:6,cardPaddingX:8,cardPaddingY:6,headingPadX:8,headingPadY:4,moduleGap:5,cardY:5,fieldGap:6});
  if(device==='mobile'&&mode==='compact')for(const scope of ['logsView','terminalHosts'])put(scope,{rowPadX:3,rowPadY:2,tableHeadPadX:3,tableHeadPadY:2});
  put('settingNetdisk',{bottom:3,cardColumns:device==='mobile'?3:4,cardMinWidth:device==='mobile'?240:210,cardX:device==='mobile'?8:4,cardY:device==='mobile'?8:4,cardPadding:6,cardPaddingX:device==='mobile'?10:8,cardPaddingY:device==='mobile'?8:6,modulePadY:0});
 }
 return snapshot;
}
function spacingBuiltinMatches(values,mode){
 const a=spacingGlobalSnapshot(values),b=spacingBuiltinSnapshot(mode);
 return Object.keys(a).length===Object.keys(b).length&&Object.entries(b).every(([k,v])=>a[k]===v);
}
// Detect the selected built-in density from shared global values only.
// Per-page custom spacing remains independent and does not disable compact-page refinements.
function spacingBuiltinGlobalMatches(values,mode){
 const snapshot=spacingBuiltinSnapshot(mode),keys=Object.keys(snapshot).filter(k=>k.startsWith('spacing.desktop.global.')&&Object.hasOwn(values,k));
 return keys.length>=17&&keys.every(k=>values[k]===snapshot[k]);
}
function spacingDetectedBuiltin(values){return 'compact';}
function spacingGlobalSnapshot(values){
 return Object.fromEntries(Object.entries(values).filter(([k,v])=>v!==null&&spacingScalarValid(k,v,true)));
}
function spacingGlobalApply(values,snapshot){
 if(!spacingValid(spacingGlobalProfileKey(1),snapshot)||snapshot===null)throw Error('全局布局方案无效');
 // Restore the entire layout (both devices), including removing overrides absent from the snapshot.
 const {name,...layout}=snapshot;
  return {...Object.fromEntries(Object.keys(spacingGlobalSnapshot(values)).map(k=>[k,null])),...layout};
}
function spacingPageSnapshot(values,device,scope){
 return Object.fromEntries(spacingEditableFields(scope,device).map(f=>[f,spacingEffectiveResolved(values,device,scope,f).value]).filter(([,v])=>v!==null));
}
function spacingPageProfile(values,device,scope,slot){
 const saved=values[spacingPageProfileKey(device,scope,slot)];
 if(spacingObject(saved)&&spacingValid(spacingPageProfileKey(device,scope,slot),saved))return {saved,legacy:false};
 // Retain access to the old shared templates without writing to them or overwriting other pages.
 const legacy=Object.fromEntries(spacingPages[scope].fields.map(f=>[f,values[spacingKey(device,'preset'+slot,f)]]).filter(([f,v])=>v!==undefined&&v!==null&&spacingScalarValid(spacingKey(device,scope,f),v,true)));
 return Object.keys(legacy).length?{saved:legacy,legacy:true}:null;
}
function spacingPageApply(device,scope,profile){
 if(!profile||!spacingValid(spacingPageProfileKey(device,scope,1),profile.saved))throw Error('页面布局方案无效');
 const changes=profile.legacy?{}:Object.fromEntries(spacingPages[scope].fields.map(f=>[spacingKey(device,scope,f),null]));
 for(const [f,v] of Object.entries(profile.saved))if(f!=='name')changes[spacingKey(device,scope,f)]=v;
 return changes;
}
let spacingCompactDefaults=null;
function spacingDefaultValues(){return spacingCompactDefaults||(spacingCompactDefaults=spacingBuiltinSnapshot('compact'));}
function spacingResolved(values,device,scope,field){
 const chain=[];for(let s=scope;s;s=spacingPages[s]?.parent||(s==='global'?null:'global'))chain.push(s);
 for(const s of chain){const k=spacingKey(device,s,field),v=values[k];if(v!==null&&v!==undefined&&spacingValid(k,v))return {value:v,source:s};}
 const defaults=spacingDefaultValues();
 for(const s of chain){const k=spacingKey(device,s,field);if(Object.hasOwn(defaults,k))return {value:defaults[k],source:s,builtin:true};}
 return {value:null,source:null};
}
const spacingAliases={cardPaddingX:'cardPadding',cardPaddingY:'cardPadding',rowPadY:'rowPadding',rowPadX:'cardPadding',taskCardMinHeight:'cardMinHeight',taskHeadPadX:'cardPadding',taskHeadPadY:'cardPadding',taskBodyPadX:'cardPadding',taskBodyPadY:'cardPadding',taskFooterPadX:'cardPadding',taskFooterPadY:'cardPadding'};
function spacingAlias(scope,field){
 return scope==='qualityToolbar'&&['modulePadX','modulePadY'].includes(field)?'cardPadding':spacingAliases[field];
}
function spacingEffectiveResolved(values,device,scope,field){
 const detail=spacingResolved(values,device,scope,field),alias=spacingAlias(scope,field);
 if(scope==='filesView'&&detail.builtin&&['storagePadX','storagePadY','dockPadX','dockPadY'].includes(field)){
  if(field.startsWith('dock')){
   const module=spacingResolved(values,device,scope,field.endsWith('X')?'modulePadX':'modulePadY');
   if(!module.builtin&&module.value!==null)return module;
  }
  const legacy=spacingResolved(values,device,scope,'cardPadding');
  if(!legacy.builtin&&legacy.value!==null)return legacy;
 }
 if(!alias)return detail;
 const legacy=spacingResolved(values,device,scope,alias);
 for(let p=scope;p;p=spacingPages[p]?.parent||(p==='global'?null:'global')){if(p===detail.source&&!detail.builtin)return detail;if(p===legacy.source&&!legacy.builtin)return legacy;}
 return detail;
}
function spacingFieldChanges(values,device,scope,field,value){
 const key=spacingKey(device,scope,field),out={[key]:value};
 for(const detail of spacingPages[scope].fields)if(spacingAlias(scope,detail)===field){
  const k=spacingKey(device,scope,detail);
  if(value!==null||Object.hasOwn(values,key)&&values[k]===values[key])out[k]=value;
 }
 return out;
}
const spacingEditableCache=new Map();
function spacingEditableFields(scope,device='desktop'){
 const k=device+':'+scope;if(spacingEditableCache.has(k))return spacingEditableCache.get(k);
 const used=new Set(),audit=(owner,field)=>{for(let p=owner;p;p=spacingPages[p]?.parent||(p==='global'?null:'global'))if(p===scope)used.add(field);};
 for(const [target,p] of Object.entries(spacingPages))if(p.root&&!['terminalView','settings'].includes(target))spacingCSS({},device,target,audit);
 const excluded={
  tasksView:['cardMinHeight','taskCardMinHeight'],dnsView:['cardMinHeight','taskCardMinHeight'],
  terminalMain:['cardPadding'],terminalHosts:['cardX','cardY','fieldGap'],terminalCommands:['cardX','cardY','fieldGap'],
  settingMonitor:['headingActionHeight','headingActionPadX','headingActionFontSize','headingBadgeFontSize','headingBadgePadX','headingBadgePadY'],
  settingEditor:['headingActionHeight','headingActionPadX','headingActionFontSize','headingBadgeFontSize','headingBadgePadX','headingBadgePadY'],
  settingLayout:['cardX','cardY','headingBadgeFontSize','headingBadgePadX','headingBadgePadY'],
  settingHelp:['cardX','cardY','headingBadgeFontSize','headingBadgePadX','headingBadgePadY']
 };
 const fields=spacingPages[scope].fields.filter(f=>used.has(f)&&!(excluded[scope]||[]).includes(f)&&!(scope.startsWith('setting')&&['headingBadgeFontSize','headingBadgePadX','headingBadgePadY'].includes(f)));spacingEditableCache.set(k,fields);return fields;
}
const spacingStorage='ipsync.spacing.v1';
let spacingMemory=null;
function spacingRead(){try{return spacingMemory??Object.fromEntries(Object.entries(JSON.parse(localStorage.getItem(spacingStorage)||'{}')).filter(([k,v])=>spacingValid(k,v)&&v!==null));}catch(_){return spacingMemory||{};}}
function spacingAccept(values){
 const clean=Object.fromEntries(Object.entries(values).filter(([k,v])=>spacingValid(k,v)&&v!==null));
 try{localStorage.setItem(spacingStorage,JSON.stringify(clean));spacingMemory=null;}catch(_){spacingMemory=clean;}
}
const spacingMedia=matchMedia('(max-width:900px)');
let spacingDevice=spacingMedia.matches?'mobile':'desktop',spacingScope='overview',spacingEditMode='spacing',spacingStyle=null,spacingSaveStatus=null;
function spacingActiveScope(){
 if(activeView==='overview')return document.getElementById('qualityStatusModule').hidden?'overview':'quality';
 if(activeView==='settings')return 'setting'+activeSetting[0].toUpperCase()+activeSetting.slice(1);
 if(activeView==='terminalView'){
  for(const [id,scope] of [['termHostsTab','terminalHosts'],['termCommandsTab','terminalCommands'],['termSettingsTab','terminalSettings']])if(document.getElementById(id)?.classList.contains('active'))return scope;
  return 'terminalMain';
 }
 return Object.hasOwn(spacingPages,activeView)?activeView:'overview';
}
function spacingCSS(values,device,scope,audit=()=>{}){
 if(Object.hasOwn(spacingExtraScopes,scope))return spacingExtraCSS(values,device,scope,audit);
 const root=spacingPages[scope]?.root;if(!root)return '';
 const prefix='body[data-spacing-active]:not(#layoutPriorityA):not(#layoutPriorityB):not(#layoutPriorityC):has('+root+':not([hidden]))',scoped=prefix+' '+root,declarations=[],rules=[];
 function selector(sel){return sel==='main'?prefix+' main':sel.startsWith('@')?prefix+' '+sel.slice(1):scoped+sel;}
 function put(sel,prop,field,owner=scope){
  audit(owner,field,selector(sel),prop==='padding'?'padding-block':prop);const {value}=spacingResolved(values,device,owner,field);if(value===null)return;
  const variable='--layout-'+owner+'-'+field;
  declarations.push(variable+':'+value+'px');
  const val='var('+variable+')',target=selector(sel);
  if(prop==='padding'&&field==='cardPadding'){
   const block=val;
   const inline=val;
   rules.push(target+'{padding-block:'+block+'!important;padding-inline:'+inline+'!important;min-width:0;box-sizing:border-box}');
   return;
  }
  if(prop==='padding-inline'&&field==='cardPadding'){
   const inline=val;
   rules.push(target+'{padding-inline:'+inline+'!important;min-width:0;box-sizing:border-box}');
   return;
  }
  if(prop==='padding-block'&&field==='rowPadding'){
   const block=val;
   rules.push(target+'{padding-block:'+block+'!important;min-width:0;box-sizing:border-box}');
   return;
  }
  if(prop==='row-gap'&&field==='rowGap'){
   const gap=val;
   rules.push(target+'{row-gap:'+gap+'!important}');
   return;
  }
  let applied=val;
  if(prop==='padding-bottom'&&sel==='main'&&device==='mobile')applied='max('+applied+',env(safe-area-inset-bottom,0px))';
  rules.push(target+'{'+prop+':'+applied+'!important}');
 }
 function container(sel='',owner=scope){
  if(['cardPadding','rowPadding','rowGap'].every(field=>spacingResolved(values,device,owner,field).value===null))return;
  rule(sel,'container-type:inline-size;min-width:0');
 }
 function cards(sel,owner=scope){container(sel,owner);put(sel,'column-gap','cardX',owner);put(sel,'row-gap','cardY',owner);}
 container('');
 function layoutValue(field,owner=scope){audit(owner,field);return spacingResolved(values,device,owner,field).value;}
 function rule(sel,style){rules.push(scoped+sel+'{'+style+'}');}
 function integrated(field,sel,prop,owner=scope){
  audit(owner,field,selector(sel),prop);
  return spacingEffectiveResolved(values,device,owner,field).value;
 }
 function countRule(sel,field,owner=scope){
  const variable='--layout-'+field;
  rule(sel,variable+':'+integrated(field,sel,variable,owner));
 }
 function emptyStyle(sel,owner=scope,leading=''){
  const x=integrated('emptyPadX',sel,'padding-left',owner),y=integrated('emptyPadY',sel,'padding-top',owner);
  rule(sel,leading+'padding:'+y+'px '+x+'px!important;margin:0!important;line-height:1.5;text-align:left;overflow-wrap:anywhere');
 }
 function geometry(sel,owner=scope,work=false){
  const width=layoutValue('moduleWidth',owner),height=layoutValue(work?'workHeight':'moduleMinHeight',owner);
  audit(owner,'moduleWidth',selector(sel),'width','box');audit(owner,work?'workHeight':'moduleMinHeight',selector(sel),'height','box');
  if(width!==null)rule(sel,'width:'+width+'%!important;min-width:0!important;max-width:100%!important;box-sizing:border-box;align-self:center;justify-self:center;margin-inline:auto!important');
  if(height!==null){
   if(work){if(height>0)rule(sel,'flex:0 1 '+height+'px!important;max-height:'+height+'px!important;min-height:0!important;overflow:auto');else rule(sel,'max-height:none!important;min-height:0!important');}
   else rule(sel,'min-height:'+height+'px!important;box-sizing:border-box;align-content:start');
  }
 }
 function minimum(sel,field,owner=scope){audit(owner,field,selector(sel),'height','box');const value=layoutValue(field,owner);if(value!==null)rule(sel,'min-height:'+value+'px!important;box-sizing:border-box');}
 function rowMinimum(sel,owner=scope){audit(owner,'rowMinHeight',selector(sel),'height','box');const value=layoutValue('rowMinHeight',owner);if(value!==null)rule(sel,'height:auto!important;min-height:'+value+'px!important');}
 function grid(sel,items,owner=scope,floor=200,defaultGap=8,options={}){
  const field=options.moduleGrid?'moduleColumns':'cardColumns';
  audit(owner,field,selector(sel),'grid-template-columns','columns');if(!options.moduleGrid)audit(owner,'cardMinWidth',selector(items),'width','box');
  let count=layoutValue(field,owner),width=options.moduleGrid?null:layoutValue('cardMinWidth',owner);
  if(count===0||count===null)count=spacingDefaultValues()[spacingKey(device,owner,field)]||options.autoColumns||options.maxAutoColumns||1;
  audit(owner,options.moduleGrid?'moduleGap':'cardX',selector(sel),'column-gap');const customGap=layoutValue(options.moduleGrid?'moduleGap':'cardX',owner);
  const template=spacingGridTemplate(count,width,floor,customGap??defaultGap,device==='mobile'||options.adaptive,options.fill);
  if(template!==null){
   rule(sel,'display:grid!important;grid-template-columns:'+template+'!important;column-gap:'+(customGap??defaultGap)+'px!important;align-items:stretch;min-width:0');
   if(width!==null)rule(items,'min-width:'+((device==='mobile'||options.adaptive)?'min(100%,'+width+'px)':width+'px')+'!important');
   if(options.resetPlacement)rule(items,'grid-column:auto!important;grid-row:auto!important');
   if(options.tasks){
    const horizontal=device==='desktop'&&count===1;
    if(horizontal){
     rule(items+':not([hidden])','display:grid!important;grid-template-columns:minmax(215px,1fr) minmax(0,3.2fr) 172px!important;align-items:stretch!important;min-width:0;overflow-wrap:anywhere');
     rule(items+' .taskHead','justify-content:center!important;border-right:1px solid var(--line)!important;border-bottom:0!important;gap:5px!important');
     rule(items+' .taskCardDetails','display:grid!important;grid-template-columns:minmax(0,1.12fr) minmax(0,1fr)!important;align-items:center!important;align-content:center!important;min-width:0');
     rule(items+' .taskCardInfo','grid-row:1/3;grid-template-columns:repeat('+(scope==='dnsView'?3:2)+',minmax(0,1fr))!important;min-width:0;padding:4px 6px!important;align-content:center');
     rule(items+' .taskCardPair','gap:1px!important;min-width:0');
     rule(items+' .taskCardRun','grid-column:2;min-width:0');
     rule(items+' .taskCardMetrics','grid-column:2;min-width:0;padding:0!important');
     rule(items+' .taskCardMetrics > .ipMetric','padding:4px 3px!important;gap:2px!important;min-width:0');
     rule(items+' .taskCardFooter','display:grid!important;grid-template-columns:repeat(2,minmax(0,1fr))!important;align-content:center!important;border-left:1px solid var(--line)!important;border-top:0!important');
    }else{
     rule(items+':not([hidden])','display:flex!important;flex-direction:column!important;min-width:0;overflow-wrap:anywhere');
     rule(items+' .taskHead','border-right:0!important;justify-content:flex-start!important');
     rule(items+' .taskCardDetails','display:flex!important;flex-direction:column!important;align-items:stretch!important');
     rule(items+' .taskCardFooter','border-left:0!important;border-top:1px solid var(--line)!important');
    }
   }
  }
  if(!options.moduleGrid&&!options.tasks)minimum(items,'cardMinHeight',owner);
 }
 function tableFitRules(sel,actions=false,files=false,owner=scope){
  const table=selector(sel),rows=table+' > tbody > tr',cells=rows+' > td';
  const putRule=(target,css)=>rules.push(target+'{'+css+'}');
  const setting=(field,prop,target=table)=>{audit(owner,field,target,prop);return spacingEffectiveResolved(values,device,owner,field).value;};
  const mode=setting('tableRowMode','--fit-row-mode'),fixed=setting('tableRowFixedHeight','--fit-row-fixed'),min=setting('rowMinHeight','height',rows),max=setting('tableRowMaxHeight','--fit-row-max');audit(owner,'rowMinHeight',rows,'height','box');
  // The table's intrinsic content height may exceed these targets; never clip text.
  putRule(table,'--fit-row-mode:'+mode+';--fit-row-fixed:'+fixed+'px;--fit-row-min:'+min+'px;--fit-row-max:'+max+'px');
  // A grid-style mobile file row has more than one text line. A table's fixed
  // row height cannot be reused after converting it to a grid.
  if(device==='mobile'&&files)putRule(rows,'height:auto!important;min-height:max(46px,min(50px,var(--fit-row-min,46px)))!important;max-height:none!important;grid-auto-rows:min-content;align-content:center');
  else if(device==='mobile'&&['logsView','terminalHosts','terminalCommands'].includes(scope))putRule(rows,'height:auto!important;min-height:var(--fit-row-min,36px)!important;max-height:none!important');
  else putRule(rows,'height:var(--fit-row-height,'+(mode===0?fixed:min)+'px)!important');
  for(const [field,prop] of [['rowPadX','padding-inline'],['rowPadY','padding-block']]){
   const alias=spacingAlias(owner,field);if(alias)audit(owner,alias,cells,prop==='padding-inline'?'padding-left':'padding-top');
   putRule(cells,prop+':'+setting(field,prop==='padding-inline'?'padding-left':'padding-top',cells)+'px!important');
  }
  putRule(cells,'font-size:calc('+setting('tableRowFontSize','font-size',cells)+'px * var(--system-font-scale,1))!important;vertical-align:middle');
  if(actions){
   const group=cells+(sel.includes('qualityDetailTable')?'.qualityCopyCell':' .actions'),buttons=group+' button';
   const gap=setting('rowActionGap',sel.includes('qualityDetailTable')?'--fit-action-gap':'gap',group);putRule(group,'gap:'+gap+'px!important;--fit-action-gap:'+gap+'px');
   const height=setting('rowActionHeight','min-height',buttons),pad=setting('rowActionPadX','padding-left',buttons);
   putRule(buttons,'height:auto!important;min-height:'+height+'px!important;padding:2px '+pad+'px!important;box-sizing:border-box;line-height:1.25');
  }
  if(device==='mobile'&&files){putRule(cells,'padding:1px 3px!important;line-height:1.2!important');putRule(cells+':nth-child(n+3)','font-size:10px!important');}
  if(files)putRule(cells+' .fmFileName',device==='mobile'?'min-height:0!important;height:auto!important;padding-block:0!important;font-size:13px!important;line-height:1.25!important;white-space:normal!important':'min-height:0!important;height:auto!important;padding-block:0!important;font-size:inherit!important');
 }
 for(const [prop,f] of [['padding-top','top'],['padding-left','left'],['padding-right','right'],['padding-bottom','bottom']]){
  // The overview reserves a fixed 3px footer inset; user presets must not expand it.
  if(scope==='overview'&&f==='bottom')continue;
  put('main',prop,f);
 }
 put(' > .pageHead','margin-bottom','navGap');
 put(' > :is(.modulePageActions,.taskPageActions,.fmWindowActions)','margin-bottom','moduleGap');
 put(' > .pageHead','gap','toolbarGap');
 // Compact density uses one shared, shorter navigation rhythm across every module.
 // The same sizing applies to the expanded second-level action bars.
 if(spacingDetectedBuiltin(values)==='compact'){
  // Compact navigation dimensions must win over page-specific spacing controls.
  const bar=' > .pageHead:is(.modulePageNav,.taskPageNav,.fmPageHead)',sub=' > :is(.modulePageActions,.taskPageActions,.fmWindowActions)';
  const navStyle=(sel,subButton=false)=>{
   const h=integrated('navButtonHeight',sel,'height'),x=integrated('navButtonPadX',sel,'padding-left'),y=integrated('navButtonPadY',sel,'padding-top'),lh=integrated('navButtonLineHeight',sel,'line-height'),font=integrated('navButtonSize',sel,'font-size');
   return 'height:'+h+'px!important;min-height:'+h+'px!important;padding:'+y+'px '+x+'px!important;'+(subButton?'min-width:'+integrated('subnavButtonMinWidth',sel,'min-width')+'px!important;':'')+'line-height:'+lh+'px!important;font-size:'+font+'px!important;box-sizing:border-box!important';
  };
  rule(bar,'display:flex!important;align-items:center!important;flex-wrap:wrap!important;min-height:'+integrated('navBarHeight',bar,'min-height')+'px!important;padding:'+integrated('navBarPadY',bar,'padding-top')+'px '+integrated('navBarPadX',bar,'padding-left')+'px!important;gap:5px!important;box-sizing:border-box!important');
  const nav=bar+' > :is(.moduleNavButton,.taskNavButton,.fmStorageToggle)';
  rule(nav,navStyle(nav));
  const subStyle=sel=>'padding:'+integrated('subnavPadY',sel,'padding-top')+'px '+integrated('subnavPadX',sel,'padding-left')+'px!important;gap:5px!important';
  rule(sub,subStyle(sub)+';min-height:0!important;box-sizing:border-box!important');
  rule(sub+' button',navStyle(sub+' button',true));
  rule(' #termActions',subStyle(' #termActions'));
  rule(' #termActions > :is(button,select)',navStyle(' #termActions > :is(button,select)'));
  // Every visible top-level module is separated by exactly 4px. File management is a flex column,
  // so use its native gap instead of margins (storage/action panels can open independently).
  if(scope==='filesView'){
   rule('','gap:'+layoutValue('moduleGap')+'px!important');
   rule(' > .fmPageHead','margin:0!important');
   rule(' > :is(#fmWindowActions,#fmStorageHost,#fmDesktop,#fmDock)','margin:0!important');
   rule(' > #fmWindowActions .fmDesktopActions','gap:5px!important;padding:0!important;margin:0!important');
  }else{
   rule(' > :not([hidden])','margin-block-start:0!important');
   rule(' > :not([hidden]):has(~ :not([hidden]))','margin-block-end:'+layoutValue('moduleGap')+'px!important');
   rule(' > .pageHead:not([hidden]):has(~ :not([hidden]))','margin-block-end:'+layoutValue('navGap')+'px!important');
   rule(' > :not([hidden]):not(:has(~ :not([hidden])))','margin-block-end:0!important');
  }
  const gap=layoutValue('toolbarGap');rule(' > .pageHead:is(.modulePageNav,.taskPageNav,.fmPageHead)','gap:'+gap+'px!important');rule(' > :is(.modulePageActions,.taskPageActions,.fmWindowActions)','gap:'+gap+'px!important');rule(' #termActions','gap:'+gap+'px!important');
  if(scope==='filesView')rule(' > .fmPageHead','margin-bottom:'+(layoutValue('navGap')-layoutValue('moduleGap'))+'px!important');
 }
 if(scope==='overview'){
  // Keep the overview tabs and four live KPI cards visible; only the two status panels share the remaining height.
  rule(' > .pageHead:is(.modulePageNav,.taskPageNav,.fmPageHead)','flex:0 0 auto!important');
  rule(' > #overviewMetrics','flex:0 0 auto!important;min-width:0');
  rule(' #statusPanel',device==='mobile'?'flex:0 0 auto!important;min-height:0!important':'flex:1 1 0!important;min-height:0!important');
  cards(' > .metrics','overviewMetrics');put(' > .metrics > .metric','padding','cardPadding','overviewMetrics');
  put(' > .metrics','margin-bottom','moduleGap');put(' #statusPanel','gap','moduleGap');
  container(' #statusPanel','overview');
  for(const [id,owner] of [['#statusList','overviewSync'],['#dnsStatusList','overviewDns']]){
   container(' '+id,owner);
   put(' '+id,'row-gap','rowGap',owner);
   put(' '+id+' > .stateRow','padding-block','rowPadding',owner);
   put(' '+id+' > .stateRow','padding-inline','cardPadding',owner);
   if(spacingResolved(values,device,owner,'rowGap').value!==null){
    rule(' '+id+' > .stateRow .stateName > div','display:grid;align-content:center;min-width:0');
    put(' '+id+' > .stateRow .stateName > div','row-gap','rowGap',owner);
   }
   put(' '+id,'padding','cardPadding',owner);
   emptyStyle(' '+id+' > .empty',owner);if(device==='desktop')countRule(' '+id,'overviewPageCount',owner);
  }
  put(' #statusPanel .moduleHeading','padding','cardPadding','overview');
 }else if(scope==='quality'){
  container(' #qualityStatusModule .qualityBody');
  container(' #qualityStatusModule .qualityListing');
  container(' #qualityStatusModule .qualityRankGrid','qualityRank');
  put(' #qualityStatusModule .qualityBody','gap','moduleGap');put(' #qualityResults','gap','moduleGap');
  rule(' #qualityResults','display:grid;min-width:0;align-content:start');
  rule(' #qualityResults > :is(.qualityMetrics,.qualityListing,.qualityHint,.qualityNotes)','margin-block:0!important');
  rule(' #qualityStatusModule .qualityRankGrid','box-sizing:border-box');
  cards(' #qualityStatusModule .qualityMetrics','qualityMetrics');put(' #qualityStatusModule .qualityMetric','padding','cardPadding','qualityMetrics');
  put(' #qualityStatusModule :is(.qualityToolbar,.qualitySourceActions,.qualitySourceControl)','gap','toolbarGap','qualityToolbar');
  if(device==='desktop'){
   const toolbar=' #qualityStatusModule .qualityToolbar';
   // The source field consumes spare width; action groups retain their intrinsic size.
   rule(toolbar,'display:flex!important;flex-wrap:nowrap!important;align-items:center!important;min-width:0;box-sizing:border-box');
   rule(toolbar+' .qualitySourceField','display:flex;flex:1 1 0;min-width:'+integrated('toolbarSourceMinWidth',toolbar+' .qualitySourceField','min-width','qualityToolbar')+'px;align-items:center;margin:0');
   rule(toolbar+' .qualitySourceControl','flex:1 1 0;min-width:0;flex-wrap:nowrap');
   rule(toolbar+' #qualitySource','flex:1 1 0;min-width:0;max-width:100%;text-overflow:ellipsis');
   rule(toolbar+' .qualitySourceActions','flex:0 0 auto;flex-wrap:nowrap;align-items:center;margin:0');
   rule(toolbar+' .qualityPeriod','display:flex;flex:0 0 auto;align-items:center;margin:0;padding-inline-start:'+integrated('toolbarPeriodInset',toolbar+' .qualityPeriod','padding-inline-start','qualityToolbar')+'px');
   put(toolbar+' :is(.qualitySourceField,.qualityPeriod)','gap','toolbarGap','qualityToolbar');
   const controls=toolbar+' :is(button,select)',h=integrated('toolbarControlHeight',controls,'height','qualityToolbar');rule(controls,'box-sizing:border-box;height:'+h+'px;min-height:'+h+'px;margin:0;align-self:center');
   rule(toolbar+' button','flex:0 0 auto;white-space:nowrap');
  }else put(' #qualityStatusModule .qualityToolbar','padding','cardPadding','qualityToolbar');
  put(' #qualityStatusModule .qualityListing','padding','cardPadding','qualityRank');
  countRule(' #qualityStatusModule .qualityRankGrid','rankRowCount','qualityRank');
  put(' #qualityStatusModule .qualityRankGrid','column-gap','cardX','qualityRank');put(' #qualityStatusModule .qualityRankGrid','row-gap','rowGap','qualityRank');
  put(' #qualityStatusModule .qualityRankDetail','row-gap','rowGap','qualityRank');
  put(' #qualityStatusModule .qualityRankRow','padding-block','rowPadding','qualityRank');
  put(' #qualityStatusModule .qualityRankRow','padding-inline','cardPadding','qualityRank');
 }else if(scope==='tasksView'||scope==='dnsView'){
  const list=scope==='tasksView'?' #tasks':' #dnsTasks';cards(list);container(list+' > .task');
  rule(list+' > :is(.empty,.panel:has(>p.empty))','grid-column:1/-1');
  emptyStyle(list+' .empty');countRule(list,'taskPageCount');if(device==='desktop')countRule(list,'taskAutoMinHeight');
  put(list+' > .task :is(.taskHead,.taskCardDetails,.taskCardFooter)','padding','cardPadding');
  container(list+' > .task .taskCardDetails');container(list+' > .task .taskCardMetrics');
  put(list+' .taskCardInfo','padding','cardPadding');put(list+' .ipMetric','padding','cardPadding');
  put(list+' .taskSettingTile','padding','cardPadding');put(list+' .taskRunSwitch','padding','cardPadding');put(list+' .taskRunSelectTile','padding','cardPadding');
  put(list+' > .task .taskCardDetails','gap','fieldGap');put(' > .taskPageActions','gap','toolbarGap');
 }else if(scope==='filesView'){
  container(' #fmStorageHost');container(' #fmDock');
  if(spacingDetectedBuiltin(values)!=='compact'){
   put(' > :is(#fmStorageHost,#fmWindowActions)','margin-bottom','moduleGap');put(' > #fmDock','margin-top','moduleGap');
  }
  put(' > .pageHead','padding','cardPadding');put(' #fmStorageHost .fmStoragePanel','padding','cardPadding');put(' #fmDock','padding','cardPadding');
  if(device==='desktop'){
   // Match the expanded window actions bar; keep explicitly configured panel padding.
   const storage=' #fmStorageHost .fmStoragePanel',group=' #fmStorageHost .fmConnectionGroup',connection=' #fmStorageHost .fmConnection',select=' #fmStorageHost :is(.fmInlineGithub,.fmLocation) select',connections=' #fmStorageHost [data-fm-id="fmConnections"]';
   rule(storage,'padding:'+integrated('storagePadY',storage,'padding-top')+'px '+integrated('storagePadX',storage,'padding-left')+'px!important');
   rule(connections,'padding:0!important;gap:'+integrated('storageGroupGap',connections,'gap')+'px!important;align-items:center!important');
   rule(group,'gap:'+integrated('storageGap',group,'gap')+'px!important;padding-right:'+integrated('storageGroupGap',group,'padding-right')+'px!important');
   rule(group+':last-child','padding-right:0!important');
   const storageControl=(sel,padField)=>{const h=integrated('storageButtonHeight',sel,'height');return 'height:'+h+'px!important;min-height:'+h+'px!important;padding:'+integrated('storageButtonPadY',sel,'padding-top')+'px '+integrated(padField,sel,'padding-left')+'px!important;line-height:'+integrated('storageButtonLineHeight',sel,'line-height')+'px!important;font-size:'+integrated('storageButtonSize',sel,'font-size')+'px!important;box-sizing:border-box!important';};
   rule(connection,storageControl(connection,'storageButtonPadX')+';flex:none;align-items:center');
   rule(select,storageControl(select,'storageSelectPadX'));
   const icon=connection+' svg',size=integrated('storageIconSize',icon,'width');rule(icon,'width:'+size+'px;height:'+size+'px');
  }
  const picker=' #fmStorageHost .fmConnectionPickerMenu',types=' #fmStorageHost .fmConnectionTypes',controls=' #fmStorageHost :is(.fmConnectionType,.fmConnectionPickerToggle,.fmManageConnections)',row=' #fmStorageHost .fmConnectionPick',search=' #fmStorageHost .fmConnectionSearchRow input',footer=' #fmStorageHost .fmConnectionResizeBar';
  const settings=[['storageButtonHeight',controls,'min-height'],['storageButtonPadX',controls,'padding-left'],['storageButtonPadY',controls,'padding-top'],['storageButtonSize',controls,'font-size'],['storageButtonLineHeight',controls,'line-height'],['storageGap',types,'gap'],['storageGroupGap',' #fmStorageHost [data-fm-id="fmConnections"]','gap'],['storageIconSize',row+' svg','width']];
  for(const [field,sel,prop] of settings){
   const r=spacingEffectiveResolved(values,device,scope,field);audit(scope,field,selector(sel),prop);
   if(!r.builtin&&r.value!==null){const props=prop==='padding-left'?['padding-inline']:prop==='padding-top'?['padding-block']:prop==='width'?['width','height']:[prop];rule(sel,props.map(key=>key+':'+r.value+'px!important').join(';'));}
  }
  for(const [field,variable,prop] of [['storagePickerWidth','--fm-picker-default-width','width'],['storagePickerHeight','--fm-picker-default-height','max-height']]){
   const value=integrated(field,picker,prop);rule(picker,variable+':'+value+'px');
  }
  for(const [field,sel,prop] of [['storagePickerRadius',picker,'border-radius'],['storagePickerRowHeight',row,'min-height'],['storagePickerSearchHeight',search,'min-height'],['storagePickerFooterHeight',footer,'min-height']]){
   rule(sel,prop+':'+integrated(field,sel,prop)+'px!important');
  }
  put(' :is(.fmPageHead,.fmToolbar,.fmDesktopActions,.fmStoragePanel)','gap','toolbarGap');
  if(spacingDetectedBuiltin(values)==='compact')rule(' > #fmWindowActions .fmDesktopActions','gap:'+layoutValue('toolbarGap')+'px!important;padding:0!important;margin:0!important');
  put(' .fmWindow .fmTable td','padding-block','rowPadding');
 }else if(scope.startsWith('terminal')){
  container(' #termAux');container(' #serverPanel');container(' .serverOverview');
  put(' #serverPanel .serverOverviewItem','padding','cardPadding');
  put(' #termMain','gap','moduleGap');if(spacingDetectedBuiltin(values)!=='compact')put(' :is(#termAux,#serverPanel)','margin-top','moduleGap');
  put(' :is(.termTabBar,.termCommandBar,.termHostToolbar,.terminalSettingsActions)','gap','toolbarGap');
  cards(' .terminalSettingsGrid');put(' .terminalSettingsForm','gap','fieldGap');put(' .terminalSettingsCard','padding','cardPadding');
  if(scope==='terminalHosts')put(' #serverPanel','padding','cardPadding');
  else if(scope==='terminalCommands')put(' #termAux','padding','cardPadding');
  if(scope==='terminalHosts'||scope==='terminalCommands')put(' .termHostToolbar','padding','cardPadding');
  put(' .termHostTableWrap td','padding-block','rowPadding');
 }else if(scope.startsWith('unified')){
  cards(' .unifiedContent');put(' > .taskPageActions','gap','toolbarGap');
 }else if(scope.startsWith('setting')){
  for(const sel of [' .settingsBody',' #systemPreferences',' #helpPreferences',' #monitorTool',' #layoutPreferences',' .spacingManagementBody',' .spacingProfileCards'])container(sel);
  put(' :is(.settingsBody,#systemPreferences,#helpPreferences,#monitorTool,#layoutPreferences)','gap','moduleGap');
  put(' :is(.settingsPanel>.heading,#advancedPanel)','margin-bottom','moduleGap');
  cards(' :is(.configCardGrid,.monitorManagementGrid,.spacingEditorGrid)');
  put(' :is(.systemPrefCard,.configCard,.monitorSettingsCard,.helpPrefCard,.externalEditorCard,.webdavOptionsCard,.webdavAuthCard,.monitorAssignmentsCard,.monitorRulesCard,.monitorPlanCard,.serverFormCard,.editorStudioCard,.studioCard,.themePreviewCard,.spacingManagementCard,.spacingProfileCard)','padding','cardPadding');
  if(scope==='settingNetdisk'){cards(' #netdiskConnections');put(' #netdiskConnections > .fmShareRow','padding','cardPadding');put(' #netdiskTool > .heading','margin-bottom','moduleGap');}
  put(' :is(.formgrid,.configCardFields,.systemPrefGrid,.spacingFields)','gap','fieldGap');put(' > .modulePageActions','gap','toolbarGap');
 }else if(scope==='logsView'){
  container(' .logToolbar');
  put(' > .logSubNav','margin-bottom','moduleGap');put(' .logToolbar','padding','cardPadding');put(' :is(.logToolbar,.logFilters)','gap','toolbarGap');put(' .logDataTable td','padding-block','rowPadding');
 }
 function px(sel,prop,field,owner=scope){
  const sizeProp=prop==='min-height'?'height':prop,kind=prop==='min-height'?'box':undefined;
  audit(owner,field,selector(sel),sizeProp,kind);const alias=spacingAlias(owner,field);if(alias)audit(owner,alias,selector(sel),sizeProp,kind);const resolved=spacingEffectiveResolved(values,device,owner,field),n=resolved.value;
  if(n!==null){
   rule(sel,prop+':'+n+'px!important');
   // A nonzero manually requested border must remain visible even on originally borderless elements.
   if(prop==='border-width'&&n>0&&!resolved.builtin)rule(sel,'border-style:solid!important;border-color:var(--line)!important');
  }
 }
 function applyFrame(sel,owner=scope){px(sel,'padding-inline','modulePadX',owner);px(sel,'padding-block','modulePadY',owner);px(sel,'border-radius','moduleRadius',owner);px(sel,'border-width','moduleBorderWidth',owner);}
 function applyHeading(sel,owner=scope){
  px(sel,'min-height','headingMinHeight',owner);px(sel,'padding-inline','headingPadX',owner);px(sel,'padding-block','headingPadY',owner);px(sel,'gap','headingActionGap',owner);
  px(sel+' :is(h2,h3)','font-size','headingTitleSize',owner);px(sel+' :is(p,.editorStudioHeading > span)','font-size','headingDescSize',owner);px(sel+' :is(p,.editorStudioHeading > span)','margin-top','headingDescGap',owner);
  px(sel+' .moduleHeadingActions','gap','headingActionGap',owner);px(sel+' .actions','gap','headingActionGap',owner);
  for(const target of [sel+' > button',sel+' .moduleHeadingActions :is(button,a)',sel+' .actions :is(button,a)']){
   px(target,'height','headingActionHeight',owner);px(target,'min-height','headingActionHeight',owner);px(target,'padding-inline','headingActionPadX',owner);px(target,'font-size','headingActionFontSize',owner);
  }
  px(sel+' .pill','font-size','headingBadgeFontSize',owner);px(sel+' .pill','padding-inline','headingBadgePadX',owner);px(sel+' .pill','padding-block','headingBadgePadY',owner);
 }
 function applyCard(sel,owner=scope){px(sel,'padding-inline','cardPaddingX',owner);px(sel,'padding-block','cardPaddingY',owner);px(sel,'border-radius','cardRadius',owner);px(sel,'border-width','cardBorderWidth',owner);}
 function applyTableHead(sel,owner=scope){px(sel,'min-height','tableHeadHeight',owner);if(sel.endsWith(' th'))px(sel,'height','tableHeadHeight',owner);px(sel,'padding-inline','tableHeadPadX',owner);px(sel,'padding-block','tableHeadPadY',owner);px(sel,'font-size','tableHeadFontSize',owner);}
 function applyRows(sel,owner=scope){
  px(sel,'min-height','rowMinHeight',owner);px(sel,'padding-inline','rowPadX',owner);px(sel,'padding-block','rowPadY',owner);px(sel,'border-radius','rowRadius',owner);px(sel,'border-width','rowBorderWidth',owner);
  px(sel+' .stateName strong','font-size','rowTitleSize',owner);px(sel+' .stateName p','font-size','rowDescSize',owner);px(sel+' .ipMetric strong','font-size','rowMetricSize',owner);
  px(sel+' .taskIcon','width','rowIconSize',owner);px(sel+' .taskIcon','height','rowIconSize',owner);px(sel+' .taskIcon','flex-basis','rowIconSize',owner);
  px(sel+' .actions','gap','rowActionGap',owner);px(sel+' .actions button','height','rowActionHeight',owner);px(sel+' .actions button','min-height','rowActionHeight',owner);px(sel+' .actions button','padding-inline','rowActionPadX',owner);
 }
 function applyTaskCards(list,owner=scope){
  const cardsSel=list+' > .task';
  px(cardsSel,'min-height','taskCardMinHeight',owner);px(cardsSel,'border-radius','taskCardRadius',owner);px(cardsSel,'border-width','taskCardBorderWidth',owner);
  audit(owner,'cardHeight',selector(cardsSel),'height','box');const fixed=layoutValue('cardHeight',owner);
  if(fixed>0&&device==='mobile'){rule(cardsSel,'height:auto!important;min-height:'+fixed+'px!important;max-height:none!important;overflow:visible!important');}
  else if(fixed>0){rule(cardsSel,'height:'+fixed+'px!important;min-height:0!important;max-height:'+fixed+'px!important;box-sizing:border-box!important;align-self:start!important;overflow:auto!important');rule(cardsSel+' > *','flex-shrink:0!important');}
  else if(device==='desktop')rule(cardsSel,'height:var(--task-page-row-height,auto)!important;box-sizing:border-box!important;align-self:start!important;overflow:auto!important');
  px(cardsSel+' .taskHead','min-height','taskHeadMinHeight',owner);px(cardsSel+' .taskHead','padding-inline','taskHeadPadX',owner);px(cardsSel+' .taskHead','padding-block','taskHeadPadY',owner);
  px(cardsSel+' .taskIdentity strong','font-size','taskHeadTitleSize',owner);px(cardsSel+' .taskIdentity small','font-size','taskHeadDescSize',owner);
  px(cardsSel+' .taskHead .actions','gap','taskHeadActionGap',owner);px(cardsSel+' .taskHead .actions button','height','taskHeadActionHeight',owner);px(cardsSel+' .taskHead .actions button','min-height','taskHeadActionHeight',owner);
  px(cardsSel+' .taskBody','padding-inline','taskBodyPadX',owner);px(cardsSel+' .taskBody','padding-block','taskBodyPadY',owner);
  px(cardsSel+' .taskCardDetails','padding-inline','taskBodyPadX',owner);px(cardsSel+' .taskCardDetails','padding-block','taskBodyPadY',owner);
  px(cardsSel+' .taskCardInfo','gap','taskInfoGap',owner);px(cardsSel+' .taskCardPair small','font-size','taskInfoLabelSize',owner);px(cardsSel+' .taskCardPair > span','font-size','taskInfoValueSize',owner);
  px(cardsSel+' .taskCardRun','gap','taskRunGap',owner);px(cardsSel+' .taskCardRun','font-size','taskStatusSize',owner);px(cardsSel+' .taskCardRun > :is(span,small,strong)','font-size','taskStatusSize',owner);
  px(cardsSel+' .taskCardMetrics','gap','taskMetricGap',owner);px(cardsSel+' .taskCardMetrics .ipMetric > :is(span,small)','font-size','taskMetricLabelSize',owner);px(cardsSel+' .taskCardMetrics .ipMetric > strong','font-size','taskMetricValueSize',owner);
  px(cardsSel+' .taskCardFooter','padding-inline','taskFooterPadX',owner);px(cardsSel+' .taskCardFooter','padding-block','taskFooterPadY',owner);px(cardsSel+' .taskCardFooter','gap','taskFooterActionGap',owner);
  px(cardsSel+' .taskCardFooter button','height','taskFooterActionHeight',owner);px(cardsSel+' .taskCardFooter button','min-height','taskFooterActionHeight',owner);px(cardsSel+' .taskCardFooter button','padding-inline','taskFooterActionPadX',owner);px(cardsSel+' .taskCardFooter button','font-size','taskFooterActionFontSize',owner);
 }
 if(scope==='overview'){
  applyFrame(' #statusPanel','overview');applyCard(' > .metrics > .metric','overviewMetrics');
  for(const [id,owner,group,list] of [['#syncStatusModule','overviewSync','#syncStatusGroup','#statusList'],['#dnsStatusModule','overviewDns','#dnsStatusGroup','#dnsStatusList']]){
   applyFrame(' '+id,owner);applyHeading(' '+id+' .moduleHeading',owner);applyTableHead(' '+group+' .tableHead',owner);applyRows(' '+list+' > .stateRow',owner);
  }
 }else if(scope==='quality'){
  applyFrame(' #qualityStatusModule','quality');applyCard(' #qualityStatusModule .qualityMetric','qualityMetrics');applyCard(' #qualityStatusModule .qualityListing','qualityRank');applyFrame(' #qualityStatusModule .qualityToolbar','qualityToolbar');
  const rank=' #qualityStatusModule .qualityRankRow';
  for(const [prop,field] of [['padding-inline','rowPadX'],['padding-block','rowPadY'],['border-radius','rowRadius'],['border-width','rowBorderWidth']])px(rank,prop,field,'qualityRank');
  px(rank+' .qualityRankName','font-size','rowTitleSize','qualityRank');px(rank+' .qualityRankShare','font-size','rowDescSize','qualityRank');px(rank+' .qualityRankCount','font-size','rowMetricSize','qualityRank');px(rank+' .qualityRankNumber','width','rowIconSize','qualityRank');px(rank+' .qualityRankNumber','height','rowIconSize','qualityRank');px(rank+' .qualityRankNumber','min-width','rowIconSize','qualityRank');px(rank+' .qualityRankActions','gap','rowActionGap','qualityRank');px(rank+' .qualityRankActions button','height','rowActionHeight','qualityRank');px(rank+' .qualityRankActions button','min-height','rowActionHeight','qualityRank');px(rank+' .qualityRankActions button','padding-inline','rowActionPadX','qualityRank');
  if(device==='mobile'){rule(rank,'height:auto!important;min-height:58px!important;align-items:center!important;gap:8px!important');rule(rank+' .qualityRankActions button','height:auto!important;min-height:34px!important;white-space:nowrap');}
 }else if(scope==='overviewMetrics'){applyCard(' > .metrics > .metric',scope);
 }else if(scope==='tasksView'||scope==='dnsView'){const list=scope==='tasksView'?' #tasks':' #dnsTasks';applyFrame(list,scope);applyTaskCards(list,scope);
 }else if(scope==='filesView'){
  applyFrame(' #fmDesktop',scope);applyFrame(' #fmStorageHost',scope);applyFrame(' #fmDock',scope);
  if(device==='desktop'){
   // The dock must fit its tallest tab, including borders and the active indicator.
   // Avoid a fixed height or vertical clipping; allow horizontal overflow for many windows.
   const title=' .fmWindow .fmTitleBar',control=title+' .fmWindowControl';
   px(title,'min-height','headingMinHeight',scope);px(title,'padding-block','headingPadY',scope);
   px(control,'height','headingActionHeight',scope);px(control,'min-height','headingActionHeight',scope);
   rule(title,'box-sizing:border-box;flex:0 0 auto;align-items:center');
   rule(control,'box-sizing:border-box;padding-block:0;line-height:1');
   // The workspace already grows into the remaining height. Do not change the window geometry or file row sizes.
   const dock=' #fmDock',label=dock+' .fmDockLabel',tabs=dock+' .fmWindowTabs',tab=dock+' .fmWindowTab';
   rule(dock,'padding-inline:'+integrated('dockPadX',dock,'padding-left')+'px!important');
   rule(dock,'padding-block:'+integrated('dockPadY',dock,'padding-top')+'px!important');
   rule(dock,'min-height:'+integrated('dockHeight',dock,'min-height')+'px!important;box-sizing:border-box!important;align-items:center!important;flex-shrink:0!important;gap:'+integrated('dockGap',dock,'gap')+'px');
   rule(label,'margin-inline-start:'+integrated('dockLabelInset',label,'margin-inline-start')+'px;align-self:center;white-space:nowrap');
   rule(tabs,'min-height:'+integrated('dockTabsHeight',tabs,'min-height')+'px!important;padding:'+integrated('dockTabsPadY',tabs,'padding-top')+'px '+integrated('dockTabsPadX',tabs,'padding-left')+'px!important;align-items:center!important;overflow-x:auto;overflow-y:hidden;box-sizing:border-box!important');
   rule(tab,'min-height:'+integrated('dockTabHeight',tab,'min-height')+'px!important;height:auto!important;padding:'+integrated('dockTabPadY',tab,'padding-top')+'px '+integrated('dockTabPadX',tab,'padding-left')+'px!important;line-height:'+integrated('dockTabLineHeight',tab,'line-height')+'px!important;box-sizing:border-box!important;flex-shrink:0!important');
  }
  applyTableHead(' .fmWindow .fmTable th',scope);px(' .fmWindow .fmTable td','padding-inline','rowPadX');px(' .fmWindow .fmTable td','padding-block','rowPadY');
  if(device==='mobile'){
   rule(' .fmWindow .fmTable th','height:auto!important;min-height:0!important;padding:1px 3px!important;line-height:1.2!important;font-size:10px!important');
   rule(' .fmWindow .fmTable td','padding:1px 3px!important;line-height:1.2!important;min-height:0!important');
   rule(' .fmWindow .fmTable td:nth-child(n+3)','font-size:10px!important');
  }
 }else if(scope.startsWith('terminal')){const panel=scope==='terminalMain'?' #termMain':scope==='terminalHosts'?' #serverPanel':' #termAux';applyFrame(panel,scope);if(scope==='terminalHosts'||scope==='terminalCommands'){applyTableHead(' .termHostTableWrap th');px(' .termHostTableWrap td','padding-inline','rowPadX');px(' .termHostTableWrap td','padding-block','rowPadY');}if(scope==='terminalSettings')applyCard(' .terminalSettingsCard');
 }else if(scope.startsWith('unified')){applyCard(' .unifiedContent > .unifiedCard',scope);
 }else if(scope.startsWith('setting')){
  const settingsTargets={
   settingWebdav:[' #globals > [data-profile-service=webdav]',' .heading',' .configCard'],
    settingNetdisk:[' #netdiskTool',' .heading',' .fmShareRow'],
   settingGithub:[' #globals > [data-profile-service=github]',' .heading',' .configCard'],
   settingCloudflare:[' #globals > [data-profile-service=cloudflare]',' .heading',' .configCard'],
   settingMonitor:[' #monitorTool',' .monitorDashboardHead',' .monitorSettingsCard'],
   settingEditor:[' #editorTool',' .editorStudioHead',' .editorStudioCard'],
   settingAdvanced:[' #systemPreferences',' .systemPrefHeading',' .systemPrefCard'],
   settingHelp:[' #helpPreferences',' .systemPrefHeading',' .helpPrefCard'],
   settingLayout:[' #layoutPreferences',' .spacingSectionHead',' .spacingManagementCard']
  };
  const spec=settingsTargets[scope];
  if(spec){const [frame,heading,card]=spec;applyFrame(frame,scope);applyHeading(frame+heading,scope);applyCard(frame+card,scope);}
  if(scope==='settingAdvanced'){
   // Backup is a sibling settings card, not the outer module frame. Use the same
   // card insets and actual fold heading as Restore Defaults and the other cards.
   applyCard(' #advancedPanel',scope);
   applyHeading(' #advancedPanel > .systemPrefBackupHeading',scope);
  }

 }else if(scope==='logsView'){applyFrame(' .logManagement',scope);applyTableHead(' .logDataTable th',scope);px(' .logDataTable td','padding-inline','rowPadX');px(' .logDataTable td','padding-block','rowPadY');}
 // Geometry is scoped to the active main page, never dialogs.
 if(scope==='overview'){
  geometry(' > .metrics','overviewMetrics');
  grid(' > .metrics',' > .metrics > .metric','overviewMetrics',device==='mobile'?145:160,8,{resetPlacement:true,autoColumns:device==='mobile'?2:4,maxAutoColumns:device==='mobile'?2:4});
  const scrolling=device==='mobile',flex=scrolling?'0 0 auto':'1 1 0',overflow=scrolling?'visible':'hidden';
  rule(' #statusPanel','display:flex!important;flex-direction:column!important;align-items:stretch!important;min-width:0;min-height:0!important;overflow:'+overflow+'!important');
  rule(' #statusPanel > :is(#syncStatusModule,#dnsStatusModule)','display:flex!important;flex:'+flex+'!important;flex-direction:column!important;min-width:0;min-height:0!important;width:100%!important;max-width:none!important;overflow:'+overflow+'!important;margin:0!important');
  rule(' #statusPanel .moduleHeading','flex:0 0 auto');
  rule(' #statusPanel > :is(#syncStatusModule,#dnsStatusModule) > :is(#syncStatusGroup,#dnsStatusGroup)','display:flex!important;flex:'+flex+'!important;flex-direction:column!important;min-width:0;min-height:0!important;overflow:'+overflow+'!important');
  rule(' #statusPanel :is(#syncStatusGroup,#dnsStatusGroup) > .tableHead','flex:0 0 auto');
  rule(' #statusPanel :is(#statusList,#dnsStatusList)','flex:'+flex+'!important;min-width:0;min-height:0!important;overflow:'+(scrolling?'visible':'auto')+'!important;align-content:start;box-sizing:border-box'+(scrolling?';grid-template-rows:none!important;grid-auto-rows:max-content!important;scrollbar-gutter:auto!important':''));
  rule(' #statusPanel :is(#statusList,#dnsStatusList)+.statusPager','flex:0 0 auto!important;margin:0!important');
  if(scrolling){rule(' #statusPanel > :is(#syncStatusModule,#dnsStatusModule)[hidden]','display:none!important');rule(' #statusPanel > :is(#syncStatusModule,#dnsStatusModule) > :is(#syncStatusGroup,#dnsStatusGroup)[hidden]','display:none!important');}
  for(const [id,owner] of [['#syncStatusModule','overviewSync'],['#dnsStatusModule','overviewDns']]){
   geometry(' '+id,owner);rowMinimum(' '+id+' .stateRow',owner);
   if(device==='desktop')rule(' '+id+' .stateRow','height:var(--overview-task-row-height,auto)!important;box-sizing:border-box');
   if(layoutValue('moduleWidth',owner)!==null||layoutValue('moduleColumns','overview')!==null)rule(' '+id,'container:spacing-status / inline-size');
  }
 }else if(scope==='quality'){
  geometry(' #qualityStatusModule .qualityMetrics','qualityMetrics');
  grid(' #qualityStatusModule .qualityMetrics',' #qualityStatusModule .qualityMetrics > .qualityMetric','qualityMetrics',device==='mobile'?72:180,8,{resetPlacement:true,autoColumns:3,maxAutoColumns:3});
  if(device==='mobile')rule(' #qualityStatusModule .qualityToolbar','padding:8px!important;gap:6px!important');
  geometry(' #qualityStatusModule .qualityToolbar','qualityToolbar');
  audit('qualityRank','workHeight',selector(' #qualityStatusModule .qualityRankGrid'),'height','box');audit('qualityRank','rankColumns',selector(' #qualityStatusModule .qualityRankGrid'),'grid-template-columns','columns');audit('qualityRank','rowMinHeight',selector(' #qualityStatusModule .qualityRankRow'),'height','box');
  for(const field of ['workHeight','rankColumns','rowMinHeight']){const value=layoutValue(field,'qualityRank');if(value!==null)declarations.push('--layout-qualityRank-'+field+':'+value);}
  const width=layoutValue('moduleWidth','qualityRank');
  if(width!==null)rule(' #qualityStatusModule .qualityListing','width:'+width+'%!important;min-width:0!important;max-width:100%;box-sizing:border-box;justify-self:center;margin-inline:auto');
 }else if(scope==='tasksView'||scope==='dnsView'){
  const list=scope==='tasksView'?' #tasks':' #dnsTasks';geometry(list);
  grid(list,list+' > .task',scope,300,8,{tasks:true});
 }else if(scope==='filesView'){
  geometry(' > #fmDesktop',scope,true);tableFitRules(' .fmWindow .fmTable',false,true);
 }else if(scope==='terminalMain'){
  geometry(' #termMain',scope,true);
  // Use the file manager's row-density settings. The terminal does not
  // stretch rows to fill the pane when the list has spare vertical space.
  if(device==='desktop')tableFitRules(' .termFileWorkspace .fmTable',false,true,'filesView');
 }else if(scope==='terminalHosts'||scope==='terminalCommands'){
  geometry(scope==='terminalHosts'?' #serverPanel':' #termAux',scope,true);
  tableFitRules(' .termHostTableWrap .termHostTable',true);
 }else if(scope==='terminalSettings'){
  geometry(' #termAux',scope,true);
  grid(' .settingsStudio',' .settingsStudio > .terminalSettingsStack',scope,255,8,{autoColumns:2});
  minimum(' .settingsStudio .terminalSettingsCard','cardMinHeight',scope);
  put(' .settingsStudio','column-gap','cardX');put(' .settingsStudio','row-gap','cardY');put(' .settingsStudio .terminalSettingsStack','gap','cardY');put(' .terminalSettingsGrid','gap','fieldGap');
  if(layoutValue('cardColumns')!==null||layoutValue('cardMinWidth')!==null||layoutValue('moduleWidth')!==null)rule(' .settingsStudio','grid-template-rows:auto!important;grid-auto-rows:auto!important');
 }else if(scope.startsWith('unified')){
  geometry(' > .unifiedPanel');grid(' .unifiedContent',' .unifiedContent > .unifiedCard',scope,300,10,{autoColumns:1});
  const empty=' .unifiedContent > p.muted',x=integrated('emptyPadX',empty,'padding-left'),y=integrated('emptyPadY',empty,'padding-top');rule(empty,'grid-column:1/-1;margin:0!important;padding:'+y+'px '+x+'px!important;line-height:1.5;overflow-wrap:anywhere');
  countRule(' .unifiedContent','taskPageCount');if(device==='desktop')countRule(' .unifiedContent','taskAutoMinHeight');
  const count=layoutValue('cardColumns')||1;
  if(device==='desktop')rule(' .unifiedContent > .unifiedCard','height:auto!important;min-height:var(--task-page-row-height,0px)!important;box-sizing:border-box!important;align-self:start!important;overflow:hidden!important');
  if(device==='desktop'&&count===1){
   const card=' .unifiedContent > .unifiedCard';
   rule(card+':not([hidden])','display:grid!important;grid-template-columns:minmax(228px,248px) minmax(0,1fr) minmax(156px,178px)!important;align-items:stretch!important;gap:0;min-width:0');
   rule(card+' .unifiedCardHead','display:grid;grid-template-columns:22px minmax(0,1fr);align-items:center;margin:0;gap:6px;min-width:0;overflow-wrap:anywhere');
   rule(card+' .unifiedRoute','gap:4px;min-width:0');
   rule(card+' .unifiedEndpoint','padding:5px 8px;gap:6px;font-size:12px;line-height:1.35');
   rule(card+' .unifiedCardStatus','gap:3px;min-width:0;overflow-wrap:anywhere');
   rule(card+' .unifiedCardStatus p','margin:0!important;line-height:1.35');
   rule(card+' .unifiedActions','display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:5px;align-content:center');
   rule(card+' .unifiedActions button','min-width:0;min-height:29px;padding:3px 5px;font-size:11px;white-space:nowrap');
  }else if(device==='desktop'){
   const card=' .unifiedContent > .unifiedCard';
   rule(card+':not([hidden])','grid-template-columns:minmax(0,1fr)!important;align-items:stretch!important');
   rule(card+' .unifiedCardHead','align-items:center;border-right:0;border-bottom:1px solid var(--line)');
   rule(card+' .unifiedActions','border-left:0;border-top:1px solid var(--line)');
   rule(card+' .unifiedCardStatus','display:grid');
  }
 }else if(scope.startsWith('setting')){
  const settingTargets={
   settingWebdav:' #globals > [data-profile-service=webdav]',settingNetdisk:' #netdiskTool',settingGithub:' #globals > [data-profile-service=github]',settingCloudflare:' #globals > [data-profile-service=cloudflare]',
   settingMonitor:' #monitorTool',settingEditor:' #editorTool',settingAdvanced:' #systemPreferences',settingLayout:' #layoutPreferences',settingHelp:' #helpPreferences'
  };
  const target=settingTargets[scope];if(target)geometry(target);
  if(scope==='settingWebdav'){
   // The outer body is a single column; only its inner card grid controls card columns.
   rule(target+' > .settingsBody','grid-template-columns:minmax(0,1fr)!important');
   rule(target+' .configCardGrid','grid-column:1/-1;align-self:stretch;justify-self:stretch;width:100%;max-width:none');
   rule(target+' .webdavOptionsCard','grid-column:1/-1');
  }
  if(scope==='settingAdvanced')geometry(' #advancedPanel');
  const settingGrids={
   settingWebdav:[[' .configCardGrid',' .configCardGrid > *']],settingNetdisk:[[' #netdiskConnections',' #netdiskConnections > .fmShareRow']],settingGithub:[[' .configCardGrid',' .configCardGrid > *']],settingCloudflare:[[' .configCardGrid',' .configCardGrid > *']],
   settingMonitor:[[' .monitorTopGrid',' .monitorTopGrid > *'],[' .monitorManagementGrid',' .monitorManagementGrid > *']],
   settingEditor:[[' .editorSettingsStudio',' .editorSettingsStudio > *']],settingAdvanced:[[' #systemPreferences',' #systemPreferences > .systemPrefCard']]
  };
  for(const [container,items] of settingGrids[scope]||[]){grid(container,items,scope,scope==='settingNetdisk'?210:265,8,{autoColumns:scope==='settingNetdisk'?4:scope==='settingAdvanced'?1:2,adaptive:scope==='settingNetdisk',fill:scope==='settingNetdisk'});put(container,'row-gap','cardY');}
  if(scope==='settingLayout'&&layoutValue('moduleWidth')!==null)rule(' #layoutPreferences','container:spacing-editor / inline-size');
 }else if(scope==='logsView'){
  geometry(' .logManagement',scope,true);tableFitRules(' .logDataTable');
 }
 if(scope==='quality')tableFitRules('@.qualityDialog .qualityDetailList > .qualityDetailTable[data-fit-page-size]',true);
 put('@#appSidebar :is(.navlist,.navChildren)','gap','menuGap','sidebar');put('@#appSidebar .nav','min-height','menuHeight','sidebar');
 audit('sidebar','navWidth','#appSidebar','width','box');const width=spacingResolved(values,device,'sidebar','navWidth').value;if(width!==null)declarations.push('--system-nav-width:'+width+'px');
 return (declarations.length||rules.length)?prefix+'{'+[...new Set(declarations)].join(';')+'}'+rules.join('\n'):'';
}
// Read actual, unscaled CSS-pixel measurements from the rendered preview. A
// parameter may affect several elements; retain the range rather than inventing a single value.
function spacingMeasurements(doc,win,values,device,target,scope){
 const found={},seen=new Set();
 spacingCSS(values,device,target,(owner,field,sel,prop,kind)=>{
  if(!sel||!prop||!spacingPages[scope]?.fields.includes(field))return;
  let matches=false;for(let p=owner;p;p=spacingPages[p]?.parent||(p==='global'?null:'global'))if(p===scope){matches=true;break;}if(!matches)return;
  const id=field+'|'+sel+'|'+prop+'|'+kind;if(seen.has(id))return;seen.add(id);
  for(const node of doc.querySelectorAll(sel)){
   if(!node.getClientRects().length||node.closest('[hidden]'))continue;
   const cs=win.getComputedStyle(node);if(cs.display==='none')continue;
   let n;
   if(kind==='box'){const rect=node.getBoundingClientRect();n=prop==='width'?rect.width:rect.height;if(field==='moduleWidth'){const parent=node.parentElement,w=parent?.clientWidth;if(w){const ps=win.getComputedStyle(parent);n=n/Math.max(1,w-(parseFloat(ps.paddingLeft)||0)-(parseFloat(ps.paddingRight)||0))*100;}}}
   else if(kind==='columns'){const tracks=cs.gridTemplateColumns;n=tracks&&tracks!=='none'?tracks.trim().split(/\s+/).length:NaN;}
   else n=parseFloat(cs.getPropertyValue(prop));
   if(!Number.isFinite(n))continue;
   n=Math.round(n*10)/10;
   const a=found[field]||(found[field]={min:n,max:n,count:0});a.min=Math.min(a.min,n);a.max=Math.max(a.max,n);a.count++;
  }
 });
 return found;
}
// Fixed desktop page size, with row height derived from the remaining viewport.
// The helper is shared by the console and its read-only preview.
function taskPageViewport(root,win){
 const workspace=root.closest('.workspace'),main=root.closest('main');
 const scroll=(win.scrollY||0)+(workspace?.scrollTop||0);
 const bottom=Math.max(0,parseFloat(main?win.getComputedStyle(main).paddingBottom:'3')||0);
 // A unified result pager is inside a panel; reserve the panel's trailing border,
 // padding and margin as well so its outer edge also respects the page bottom.
 const panel=root.id==='unifiedContent'?root.closest('.unifiedPanel'):null,style=panel?win.getComputedStyle(panel):null;
 const trailing=style?['paddingBottom','borderBottomWidth','marginBottom'].reduce((sum,k)=>sum+(parseFloat(style[k])||0),0):0;
 return {scroll,limit:win.innerHeight-bottom-trailing};
}
function taskPageFit(root,pager,win){
 const n=root&&win.getComputedStyle?Number(win.getComputedStyle(root).getPropertyValue('--layout-taskPageCount')):0;
 return Number.isInteger(n)&&n>=1&&n<=30?n:win.innerWidth<=900?6:8;
}
function overviewPageFit(root,win){
 if(win.innerWidth<=900)return null;
 const n=root&&win.getComputedStyle?Number(win.getComputedStyle(root).getPropertyValue('--layout-overviewPageCount')):0;
 return Number.isInteger(n)&&n>=1&&n<=20?n:5;
}
function taskPageRowHeight(availableHeight,gap,columns=1,count=8,minimum=72){
 const rows=Math.ceil(count/Math.max(1,columns));
 return Math.max(minimum,Math.floor((availableHeight-Math.max(0,gap)*(rows-1))/rows*100)/100);
}
function taskPageResizeRows(root,pager,win){
 if(win.innerWidth<=900){root.style.removeProperty('--task-page-row-height');return;}
 if(!root.getClientRects().length||!pager?.getClientRects().length)return;
 const cs=win.getComputedStyle(root),tracks=cs.gridTemplateColumns;
 const columns=tracks&&tracks!=='none'?Math.max(1,tracks.trim().split(/\s+/).length):1;
 const gap=Math.max(0,parseFloat(cs.rowGap)||0),{scroll,limit}=taskPageViewport(root,win);
 const top=root.getBoundingClientRect().top+scroll;
 const overhead=(parseFloat(cs.paddingTop)||0)+(parseFloat(cs.paddingBottom)||0)+(parseFloat(cs.borderTopWidth)||0)+(parseFloat(cs.borderBottomWidth)||0)+(parseFloat(cs.marginBottom)||0)+pager.getBoundingClientRect().height;
 const configured=cs.getPropertyValue('--layout-taskAutoMinHeight').trim(),minimum=configured===''?72:Number(configured);
 const footerGap=root.id==='unifiedContent'?5:0;
 const height=taskPageRowHeight(limit-top-overhead-footerGap,gap,columns,taskPageFit(root,pager,win),minimum);
 root.style.setProperty('--task-page-row-height',height+'px');
}
function taskPageFooter(root,pager,win){
 if(!pager)return;
 pager.style.removeProperty('margin-block-start');
 if(win.innerWidth<=900){root.style.removeProperty('--task-page-row-height');return;}
 if(!root.getClientRects().length||!pager.getClientRects().length)return;
 pager.style.setProperty('margin-block-start','0px','important');
 taskPageResizeRows(root,pager,win);
 const {scroll,limit}=taskPageViewport(root,win);
 const extra=Math.max(0,limit-pager.getBoundingClientRect().bottom-scroll);
 pager.style.setProperty('margin-block-start',extra+'px','important');
 // Correct for layout/scroll anchoring shifts after growing the footer margin.
 const after=taskPageViewport(root,win),delta=after.limit-pager.getBoundingClientRect().bottom-after.scroll;
 if(Math.abs(delta)>.5)pager.style.setProperty('margin-block-start',Math.max(0,extra+delta)+'px','important');
}
// Reserve five task slots per expanded overview status list. Measure all other
// content at its existing size; never distribute surplus to headings or pagers.
function overviewStatusRowHeight(available,gap,slots=5){return Math.max(0,Math.floor((available-gap*(slots-1))/slots*100)/100);}
function overviewStatusResize(doc,win){
 const panel=doc.getElementById('statusPanel'),lists=['statusList','dnsStatusList'].map(id=>doc.getElementById(id)).filter(Boolean);
 for(const list of lists){list.style.removeProperty('--overview-task-row-height');list.style.removeProperty('--overview-task-list-height');}
 if(!panel||win.innerWidth<=900||doc.body.dataset.spacingActive!=='overview'||!panel.getClientRects().length)return;
 const tracks=win.getComputedStyle(panel).gridTemplateColumns;
 if(tracks&&tracks!=='none'&&tracks.trim().split(/\s+/).length>1)return; // respect an explicitly configured multi-column module layout
 const visible=lists.filter(n=>n.getClientRects().length&&!n.closest('[hidden]'));
 if(!visible.length)return;
 const data=visible.map(list=>{
  const rows=[...list.children].filter(n=>n.matches('.stateRow')),shown=rows.filter(n=>!n.hidden),cs=win.getComputedStyle(list);
  const min=Math.max(0,...shown.map(n=>Math.max(n.getBoundingClientRect().height,parseFloat(win.getComputedStyle(n).minHeight)||0)));
  const gap=Math.max(0,parseFloat(cs.rowGap)||0);
  const note=[...list.children].some(n=>!n.hidden&&!n.matches('.stateRow')&&n.getClientRects().length);
  for(const row of shown)row.hidden=true;
  return {list,shown,min,gap,note,slots:overviewPageFit(list,win)};
 });
 const {scroll,limit}=taskPageViewport(visible[0],win);
 const panelBottom=panel.getBoundingClientRect().bottom+scroll;
 const share=Math.max(0,(limit-panelBottom)/visible.length);
 for(const item of data)item.base=item.list.getBoundingClientRect().height;
 for(const {list,shown,min,gap,note,base,slots} of data){
  const available=Math.max(0,share-(note?gap:0));
  const height=Math.max(min,overviewStatusRowHeight(available,gap,slots));
  list.style.setProperty('--overview-task-row-height',height+'px');
  list.style.setProperty('--overview-task-list-height',(base+slots*height+(slots-1)*gap+(note?gap:0))+'px');
  for(const row of shown)row.hidden=false;
 }
}
// Fit paginated tables to their scrolling viewport, not to the number of rows on the last page.
function fittedRowHeight(available,pageSize,mode,fixed,min,max){
 const low=Math.max(0,min),high=max>0?Math.max(low,max):Infinity;
 if(mode===0)return Math.max(0,fixed);
 // Keep subpixel precision so rounding down does not waste up to one pixel per row.
 const share=Math.floor(Math.max(0,available)/Math.max(1,pageSize)*64)/64;
 return Math.max(low,Math.min(high,share));
}
function fitTableRows(table){
 const wrap=table.parentElement,win=table.ownerDocument.defaultView;
 if(!wrap||!table.tHead||!table.getClientRects().length||!wrap.clientHeight)return;
 const css=win.getComputedStyle(table),read=(key,fallback)=>{const value=parseFloat(css.getPropertyValue(key));return Number.isFinite(value)?value:fallback;};
 const mode=read('--fit-row-mode',1),fixed=read('--fit-row-fixed',36),min=read('--fit-row-min',32),max=read('--fit-row-max',0);
 const ws=win.getComputedStyle(wrap),padding=(parseFloat(ws.paddingTop)||0)+(parseFloat(ws.paddingBottom)||0);
 const available=wrap.clientHeight-padding-table.tHead.getBoundingClientRect().height-1;
 const height=fittedRowHeight(available,Number(table.dataset.fitPageSize)||20,mode,fixed,min,max)+'px';
 if(table.style.getPropertyValue('--fit-row-height')!==height)table.style.setProperty('--fit-row-height',height);
}
let fittedTableObserver=null;
const fittedTables=new Map();
function refreshFittedTables(doc=document){
 if(doc===document){
  for(const [table,nodes] of fittedTables)if(!table.isConnected){for(const node of nodes)fittedTableObserver?.unobserve(node);fittedTables.delete(table);}
 }
 for(const table of doc.querySelectorAll('table[data-fit-page-size]')){
  fitTableRows(table);
  if(doc===document&&typeof ResizeObserver==='function'&&!fittedTables.has(table)){
   fittedTableObserver ||= new ResizeObserver(()=>refreshFittedTables());
   const nodes=[table.parentElement,table.tHead].filter(Boolean);fittedTables.set(table,nodes);
   for(const node of nodes)fittedTableObserver.observe(node);
  }
 }
}
function bindTableFit(table,pageSize){
 if(!table)return;
 table.dataset.fitPageSize=String(pageSize);
 if(table.isConnected)refreshFittedTables();
 else requestAnimationFrame(()=>{if(table.isConnected)refreshFittedTables();});
}
function spacingRefresh(draft={}){
 const scope=spacingActiveScope(),device=spacingMedia.matches?'mobile':'desktop',values=spacingRead();
 let css;
 try{const merged={...values,...draft};css=spacingCSS(merged,device,scope)+'\n'+Object.keys(spacingExtraScopes).map(k=>spacingExtraCSS(merged,device,k)).join('\n');}
 catch(error){
  // Do not persist a fallback or erase custom layouts when an override cannot be applied.
  console.error('IP Sync: 布局参数应用失败，使用内置紧凑规则',error);
  css=spacingCSS({},device,scope);
 }
 if(!css)throw Error('当前页面没有有效布局规则');
 if(!spacingStyle){spacingStyle=document.createElement('style');spacingStyle.id='customSpacingRules';document.head.append(spacingStyle);}
 if(spacingStyle.textContent!==css)spacingStyle.textContent=css;
 document.body.dataset.spacingActive=scope;
 document.body.dataset.spacingPreset=spacingDetectedBuiltin(values);
 document.body.removeAttribute('data-spacing-bootstrap');
 refreshFittedTables();if(typeof scheduleQualityRank==='function')scheduleQualityRank();if(typeof scheduleTaskPagination==='function')scheduleTaskPagination();
}
if(spacingMedia.addEventListener)spacingMedia.addEventListener('change',()=>{spacingDevice=spacingMedia.matches?'mobile':'desktop';spacingRefresh();if(activeView==='settings'&&activeSetting==='layout')renderSpacingPreferences();});
// Unsaved adjustments belong to the current scope/device and never enter browser storage or the server queue.
const spacingDrafts=new Map();
function spacingDraftFor(device=spacingDevice,scope=spacingScope){const key=device+':'+scope;if(!spacingDrafts.has(key))spacingDrafts.set(key,{});return spacingDrafts.get(key);}
function spacingDiscardDrafts(){spacingDrafts.clear();spacingStatusUpdate();}
function spacingStageDraft(draft,changes){
 const saved=spacingRead();
 for(const [k,v] of Object.entries(changes)){if(!spacingValid(k,v))throw Error('布局参数无效');if(JSON.stringify(saved[k]??null)===JSON.stringify(v??null))delete draft[k];else draft[k]=v;}
 spacingStatusUpdate();
}
function spacingStatusUpdate(){if(spacingSaveStatus?.isConnected){const pending=Object.keys(displayPending).some(k=>k.startsWith('spacing.')),preview=Object.keys(spacingDraftFor()).length>0;spacingSaveStatus.textContent=preview?'预览中 · 未保存':pending?(displayWriting?'同步中':typeof displaySaveError!=='undefined'&&displaySaveError?'同步失败':'待同步'):'已保存';spacingSaveStatus.parentElement.title=preview?'仅实时预览，点击保存并应用才保存当前范围':pending?(typeof displaySaveError!=='undefined'&&displaySaveError||'等待服务端同步（自动重试）'):'已保存到服务端';spacingSaveStatus.parentElement.dataset.pending=String(pending||preview);}}
function spacingSave(changes){
 for(const [k,v] of Object.entries(changes))if(!spacingValid(k,v))throw Error('布局参数无效');
 spacingAccept({...spacingRead(),...changes});spacingRefresh();queueDisplayPreferences(changes);
 spacingStatusUpdate();
}
// Migrate the previous built-in compact sidebar width only. Other custom widths and saved profiles remain untouched.
function spacingMigrateCompactSidebar(){return 0;}
function spacingEnsureCompactDefault(){
 const values=spacingRead(),version=values['spacing.schemaVersion'];if(version===5)return 0;
 const changes={'spacing.schemaVersion':5};
 // V1.14.56: a saved built-in layout used to explicitly store two mobile
 // quality columns. Recognize the historical snapshot, not a standalone
 // user-selected two-column override or a customized quality metrics page.
 const prefix='spacing.mobile.qualityMetrics.',column=prefix+'cardColumns';
 if(values[column]===2){
  for(const mode of ['compact','standard','relaxed']){
   const old=spacingBuiltinSnapshot(mode);old[column]=2;delete old[prefix+'cardPaddingX'];delete old[prefix+'cardPaddingY'];
   const untouched=Object.keys(values).filter(k=>k.startsWith(prefix)).every(k=>values[k]===old[k]);
   const matching=Object.keys(old).filter(k=>Object.hasOwn(values,k)&&values[k]===old[k]);
   if(untouched&&matching.length>=70){
    changes[column]=3;
    for(const field of ['cardPaddingX','cardPaddingY'])if(values['spacing.mobile.global.'+field]===old['spacing.mobile.global.'+field])changes[prefix+field]=6;
    break;
   }
  }
 }
 if(version===4){spacingSave(changes);return Object.keys(changes).length;}
 if(![2,3].includes(version)){
  const snapshot=spacingBuiltinSnapshot('compact');
  const matching=Object.keys(snapshot).filter(k=>Object.hasOwn(values,k)&&values[k]===snapshot[k]);
  if(matching.length>=70)for(const k of matching)changes[k]=null;
 }
 for(const scope of [...(values['spacing.schemaVersion']===3?[]:['tasksView','dnsView']),'unifiedArchiveView','unifiedOnewayView','unifiedTwowayView']){
  const key=spacingKey('desktop',scope,'cardColumns'),global=spacingKey('desktop','global','cardColumns');
  const current=changes[key]===null?undefined:values[key],inherited=changes[global]===null?undefined:values[global];
  if((current??inherited??1)>1)changes[key]=1;
 }
 spacingSave(changes);return Object.keys(changes).length;
}
function spacingPreset(mode,f){
 const [,lo,hi,ref]=spacingFields[f];
 if(f==='navWidth')return mode==='relaxed'?260:218;
 if(f==='menuHeight')return mode==='compact'?32:mode==='relaxed'?44:36;
 return Math.max(lo,Math.min(hi,mode==='compact'?Math.min(ref,4):mode==='relaxed'?Math.max(ref,12):ref));
}
// The editor UI keeps its navigation state separately from persisted layout settings.
let spacingGlobalSlot='1',spacingLocalSlot='1',spacingBuiltinMode='standard';
const spacingFieldGroups=[
 {label:'页面边距与基础间距',description:'页面四边、模块之间、卡片之间和表单控件之间的固定距离。',fields:['top','left','right','bottom','navGap','moduleGap','cardX','cardY','rowGap','rowPadding','toolbarGap','fieldGap']},
 {label:'模块框架',description:'控制模块整体宽度、高度、框架内边距、圆角和边框粗细。',fields:['moduleWidth','moduleMinHeight','modulePadX','modulePadY','moduleRadius','moduleBorderWidth','workHeight']},
 {label:'模块标题栏',description:'标题栏高度、内边距、标题字号、说明文字字号及两者间距。',fields:['headingMinHeight','headingPadX','headingPadY','headingTitleSize','headingDescSize','headingDescGap']},
 {label:'标题栏操作区',description:'标题栏按钮高度、字号、左右留白、按钮与标题之间的间距，以及数量标记大小。',fields:['headingActionHeight','headingActionPadX','headingActionGap','headingActionFontSize','headingBadgeFontSize','headingBadgePadX','headingBadgePadY']},
 {label:'卡片框架',description:'卡片实际高度按预览测量，0 为自动高度；最小尺寸是限制而非实际尺寸。可调整列数、内边距、圆角和边框。',fields:['cardColumns','cardMinWidth','cardHeight','cardMinHeight','cardPaddingX','cardPaddingY','cardRadius','cardBorderWidth']},
 {label:'表格标题栏',description:'控制任务名称等表格列标题的高度、左右及上下留白、文字字号。',fields:['tableHeadHeight','tableHeadPadX','tableHeadPadY','tableHeadFontSize']},
 {label:'表格行高适配',description:'固定高度或按每页条数平分可用空间；达到最小高度后允许滚动，长内容不会被裁剪。最大高度为 0 时不设上限，完整页填满可用空间；非零上限低于最小值时以最小值为准。',fields:['tableRowMode','tableRowFixedHeight','tableRowMaxHeight','tableRowFontSize']},
 {label:'数据行与指标',description:'控制数据行高度、内边距、边框、圆角、任务名称、说明文字、数字和图标尺寸。',fields:['rowMinHeight','rowPadX','rowPadY','rowRadius','rowBorderWidth','rowTitleSize','rowDescSize','rowMetricSize','rowIconSize']},
 {label:'数据行操作按钮',description:'控制每行操作按钮的高度、左右留白和按钮之间的间距。',fields:['rowActionHeight','rowActionPadX','rowActionGap']},
 {label:'任务卡片框架',description:'控制任务卡片整体最小高度、圆角和边框粗细。',fields:['taskCardMinHeight','taskCardRadius','taskCardBorderWidth']},
 {label:'任务卡片标题区',description:'控制任务名称、说明、标题区留白，以及标题区按钮的高度和间距。',fields:['taskHeadMinHeight','taskHeadPadX','taskHeadPadY','taskHeadTitleSize','taskHeadDescSize','taskHeadActionHeight','taskHeadActionGap']},
 {label:'任务卡片内容与状态',description:'分别调整内容区留白、信息项间距、标签/内容字号、运行状态字号，以及指标标签和数值字号。',fields:['taskBodyPadX','taskBodyPadY','taskInfoGap','taskInfoLabelSize','taskInfoValueSize','taskRunGap','taskStatusSize','taskMetricGap','taskMetricLabelSize','taskMetricValueSize']},
 {label:'任务卡片底栏',description:'控制底栏留白、操作按钮高度、左右内边距、按钮间距和文字字号。',fields:['taskFooterPadX','taskFooterPadY','taskFooterActionHeight','taskFooterActionPadX','taskFooterActionGap','taskFooterActionFontSize']},
 {label:'侧边导航',description:'菜单尺寸与间距。',fields:['menuGap','menuHeight','navWidth']},
 {label:'导航栏详细尺寸',description:'一级与二级导航的独立尺寸，保持当前紧凑默认值。',fields:["navBarHeight","navBarPadX","navBarPadY","navButtonHeight","navButtonPadX","navButtonPadY","navButtonSize","navButtonLineHeight","subnavPadX","subnavPadY","subnavButtonMinWidth"]},
 {label:'空任务提示',description:'无任务时的实际留白。',fields:["emptyPadX","emptyPadY"]},
 {label:'文件管理 · 存储导航与窗口栏',description:'存储连接及底部窗口栏的独立尺寸。',fields:["storagePadX","storagePadY","storageGap","storageGroupGap","storageButtonHeight","storageButtonPadX","storageSelectPadX","storageButtonPadY","storageButtonSize","storageButtonLineHeight","storageIconSize","dockHeight","dockPadX","dockPadY","dockGap","dockLabelInset","dockTabsHeight","dockTabsPadX","dockTabsPadY","dockTabHeight","dockTabPadX","dockTabPadY","dockTabLineHeight"]},
 {label:'文件管理 · 连接选择框',description:'默认宽高、圆角、搜索框和结果行尺寸；拖拽后的个人尺寸优先，可通过恢复默认重新使用此处参数。',fields:["storagePickerWidth","storagePickerHeight","storagePickerRadius","storagePickerRowHeight","storagePickerSearchHeight","storagePickerFooterHeight"]},
 {label:'优选统计 · 工具栏尺寸',description:'数据来源及统计周期控件尺寸。',fields:["toolbarControlHeight","toolbarSourceMinWidth","toolbarPeriodInset"]},
 {label:'分页与自动行高',description:'桌面按设置固定分页并分配剩余高度；手机任务列表可自行选择分页数量、自然滚动。',fields:["taskPageCount","overviewPageCount","rankRowCount","taskAutoMinHeight"]},
 {label:'文件与媒体窗口',description:'独立调整当前设备中的播放器、传输、回收站等弹窗内容区及列表。未设置时保留程序原样式。',fields:Object.keys(spacingExtraFields)},
 {label:'排列方式',description:'模块列数、卡片列数和国家分布列数按设置值固定；0 使用固定默认列数。',fields:['moduleColumns','rankColumns']}
];
function spacingGlyph(name){
 const paths={layout:'M3 4h18v16H3z M3 9h18 M9 9v11',desktop:'M3 4h18v13H3z M8 21h8 M12 17v4',mobile:'M7 2h10v20H7z M10 18h4',layers:'M12 3 2 8l10 5 10-5-10-5Z M2 12l10 5 10-5 M2 16l10 5 10-5',external:'M13 5h6v6 M19 5l-9 9 M19 13v6H5V5h6',check:'m5 12 4 4L19 6',reset:'M3 12a9 9 0 1 0 3-7 M3 4v6h6',chevron:'m9 18 6-6-6-6'};
 const svg=document.createElementNS('http://www.w3.org/2000/svg','svg'),path=document.createElementNS('http://www.w3.org/2000/svg','path');
 svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('fill','none');svg.setAttribute('stroke','currentColor');svg.setAttribute('stroke-width','1.65');svg.setAttribute('stroke-linecap','round');svg.setAttribute('stroke-linejoin','round');svg.setAttribute('aria-hidden','true');svg.classList.add('spacingGlyph');
 path.setAttribute('d',paths[name]||paths.layout);svg.append(path);return svg;
}
const spacingFoldStorage='ipsync.layoutFolds.v1';
function spacingFoldRead(){
 try{const v=JSON.parse(localStorage.getItem(spacingFoldStorage)||'{}');return v&&typeof v==='object'&&!Array.isArray(v)?v:{};}catch(_){return {};}
}
function renderSpacingPreferences(){
 const mount=$('layoutPreferences');if(!mount||mount.hidden)return;mount.replaceChildren();
 const panel=el('section',undefined,'spacingPanel spacingStudio spacingCompactStudio');
 const pending=Object.keys(displayPending).some(k=>k.startsWith('spacing.'));
 spacingSaveStatus=el('span',pending?'待同步':'已保存','spacingSaveText');spacingSaveStatus.setAttribute('role','status');spacingSaveStatus.setAttribute('aria-live','polite');
 const status=el('span',undefined,'spacingSaveBadge');status.title=pending?'等待服务端同步（自动重试）':'已保存到服务端';status.dataset.pending=String(pending);status.append(el('i',undefined,'spacingSaveDot'),spacingSaveStatus);
 const folded=spacingFoldRead();
 function sectionHead(title,description,icon){
  const row=el('div',undefined,'spacingSectionHead systemPrefHeading'),text=el('div',undefined,'systemPrefIntro');
  if(icon){const badge=el('span',undefined,'spacingSectionIcon');badge.append(spacingGlyph(icon));row.append(badge);}
  text.append(el('h3',title));if(description)text.append(el('p',description,'muted'));row.append(text);return row;
 }
 function fold(panel,id,head,body,after){
  body.classList.add('systemPrefBody');
  body.id='spacing-fold-'+id.replace(/[^a-zA-Z0-9._-]/g,'-');
  const toggle=button('',()=>{body.hidden=!body.hidden;folded[id]=body.hidden;try{localStorage.setItem(spacingFoldStorage,JSON.stringify(folded));}catch(_){}sync();if(after)after();},'secondary systemPrefFold');
  toggle.setAttribute('aria-controls',body.id);
  function sync(){const expanded=!body.hidden;panel.classList.toggle('systemPrefCollapsed',!expanded);toggle.textContent=expanded?'收起':'展开';toggle.setAttribute('aria-expanded',String(expanded));}
  body.hidden=folded[id]===true;sync();head.append(toggle);return body;
 }
 function opt(select,v,label){const o=el('option',label);o.value=v;select.append(o);}
 const basePanel=el('section',undefined,'spacingGlobalProfiles spacingBaseInfo'),baseHead=sectionHead('默认布局：紧凑布局',null,'layers');
 baseHead.append(status);
 basePanel.append(baseHead,el('p','所有页面统一使用一套手动尺寸与列数，基础默认参数作为所有页面的继承起点；需要单独调整时，在“设置范围”中选择具体页面或模块。电脑端和移动端独立适配，文件工具与影音播放窗口也可单独设置。','muted'));
 basePanel.append(el('p','移动端使用独立布局参数。调整仅预览，不自动保存；保存并应用只提交当前设备和范围。离开界面布局将放弃未保存预览。','muted'));panel.append(basePanel);
 const workspace=el('section',undefined,'spacingWorkspace'),bar=el('div',undefined,'spacingScopeBar'),scopeWrap=el('label',undefined,'spacingScopeControl'),scope=el('select');
 const scopeTitle=el('span','设置范围','spacingControlLabel');scopeWrap.append(scopeTitle,scope);
 const roots=[['基础默认',['global']],['系统状态',['overview','overviewMetrics','overviewSync','overviewDns','quality','qualityMetrics','qualityRank','qualityToolbar']],['业务页面',['tasksView','dnsView','filesView','terminalView','terminalMain','terminalHosts','terminalCommands','terminalSettings','unifiedArchiveView','unifiedOnewayView','unifiedTwowayView']],['高级设置',['settings','settingWebdav','settingNetdisk','settingGithub','settingCloudflare','settingMonitor','settingEditor','settingLayout','settingHelp','settingAdvanced']],['文件与影音窗口',['terminalFiles','mediaVideo','mediaAudio','mediaImage','filesTransfer','filesRecycle','filesShare','filesFavorites','filesTools','overviewDiagnostics']],['其他',['logsView','sidebar']]];
 const added=new Set();
 for(const [name,keys] of roots){const group=el('optgroup');group.label=name;for(const k of keys){if(!spacingPages[k])continue;opt(group,k,spacingPages[k].label);added.add(k);}scope.append(group);}
 for(const [k,p] of Object.entries(spacingPages))if(spacingIsPage(k)&&!added.has(k))opt(scope,k,p.label);
 scope.value=spacingScope;scope.setAttribute('aria-label','设置范围');
 scope.onchange=()=>{spacingRefresh();spacingScope=scope.value;renderSpacingPreferences();};
 const deviceWrap=el('label',undefined,'spacingDeviceControl'),deviceSelect=el('select');deviceSelect.setAttribute('aria-label','布局设备');opt(deviceSelect,'desktop','电脑端');opt(deviceSelect,'mobile','移动端');deviceSelect.value=spacingDevice;deviceSelect.onchange=()=>{spacingDevice=deviceSelect.value;renderSpacingPreferences();};deviceWrap.append(el('span','布局设备','spacingControlLabel'),deviceSelect);bar.append(scopeWrap,deviceWrap);
  const workHead=sectionHead('页面与模块设置'),workBody=el('div',undefined,'spacingFoldBody');workspace.append(workHead,fold(workspace,'workspace',workHead,workBody));workBody.append(bar);
 const tabs=el('div',undefined,'spacingEditTabs'),tabGroup=el('div',undefined,'spacingSegmented');
 for(const [mode,label] of [['spacing','间距设置'],['module','模块布局']]){
  const b=button(label,()=>{spacingRefresh();spacingEditMode=mode;renderSpacingPreferences();},'spacingSegment');b.setAttribute('aria-pressed',String(spacingEditMode===mode));tabGroup.append(b);
 }
 const pathNote=el('span','基础默认 / 页面 / 模块','spacingInheritance');tabs.append(tabGroup,pathNote);workBody.append(tabs);
 const fields=spacingEditableFields(spacingScope,spacingDevice),visibleFields=fields.filter(f=>Object.hasOwn(moduleFields,f)===(spacingEditMode==='module')),key=f=>spacingKey(spacingDevice,spacingScope,f);
 const draft=spacingDraftFor(),values=()=>({...spacingRead(),...draft});
 const stage=changes=>spacingStageDraft(draft,changes);
 const update=changes=>{stage(changes);renderSpacingPreferences();};
 const apply=changes=>{for(const k of Object.keys(changes))delete draft[k];spacingSave(changes);renderSpacingPreferences();};
 const changesFor=(field,value)=>spacingFieldChanges(values(),spacingDevice,spacingScope,field,value);
 const changesForFields=(fields,getValue)=>Object.assign({},...fields.map(f=>changesFor(f,getValue(f))));
 const toolbar=el('div',undefined,'spacingFieldToolbar'),density=el('div',undefined,'spacingDensity');
 if(spacingEditMode==='spacing'){
  density.append(el('span','快速预设','spacingControlLabel'));
  const choices=el('div',undefined,'spacingSegmented');
  for(const [mode,label] of [['compact','紧凑'],['standard','标准'],['relaxed','宽松']])choices.append(button(label,()=>update(changesForFields(visibleFields,f=>spacingPreset(mode,f))),'spacingSegment'));
  density.append(choices);
 }else density.append(el('p',spacingDevice==='mobile'?'移动端：按可用宽度自动减少列数，0 使用默认列数。':'固定布局：列数按设置值执行，不会随窗口宽度自动增减；0 表示使用固定默认列数。','muted'));
 const reset=button(spacingEditMode==='module'?'恢复模块布局':'恢复当前间距',()=>update(changesForFields(visibleFields,()=>null)),'spacingQuietButton');reset.prepend(spacingGlyph('reset'));reset.disabled=!visibleFields.length;
 toolbar.append(density,reset,button('保存并应用',async()=>{if(Object.keys(draft).length){const changes={...draft};spacingSave(changes);for(const k of Object.keys(changes))delete draft[k];}spacingRefresh();spacingStatusUpdate();drawPreview();if(typeof flushDisplayPreferences==='function'){await flushDisplayPreferences();if(Object.keys(displayPending).some(k=>k.startsWith('spacing.'))){notice('布局已在本机应用，服务端同步失败，请重试',true);return;}}notice('布局已保存并应用');},'primary spacingApplyButton'));
 const editor=el('div',undefined,'spacingEditorGrid'),left=el('div',undefined,'spacingEditorControls'),list=el('div',undefined,'spacingFields'),preview=el('aside',undefined,'spacingPreview');
 left.append(toolbar,list);
 const previewHead=sectionHead('实时预览',null,spacingDevice==='mobile'?'mobile':'desktop'),previewBody=el('div',undefined,'spacingFoldBody');preview.append(previewHead,fold(preview,'preview',previewHead,previewBody,()=>realPreview.update({...spacingRead(),...draft}))); 
 const measuredFields=new Map();let measurements={};
 const realPreview=createLayoutRealPreview(previewBody,spacingScope,spacingDevice,(result)=>{measurements=result;for(const refresh of measuredFields.values())refresh();});
 function drawPreview(){realPreview.update({...spacingRead(),...draft});}
 function addField(f,container){
  if(f==='tableRowMode'){
   const row=el('div',undefined,'spacingField'),meta=el('div',undefined,'spacingFieldMeta'),select=el('select'),hint=el('small','','spacingFieldHint');
   for(const [value,label] of [[1,'自适应高度'],[0,'固定高度']]){const option=el('option',label);option.value=String(value);select.append(option);}
   select.setAttribute('aria-label','表格行高模式');const inherit=button('继承',()=>{stage(changesFor(f,null));show();drawPreview();},'spacingInheritButton');
   function show(){const r=spacingEffectiveResolved(values(),spacingDevice,spacingScope,f);select.value=String(r.value??1);const own=values()[key(f)];inherit.disabled=own==null;hint.textContent=own==null?'默认 / 继承':'独立设置';row.dataset.custom=String(own!=null);}
   select.onchange=()=>{stage(changesFor(f,Number(select.value)));show();drawPreview();};meta.append(el('span','表格行高模式','spacingFieldName'),hint);row.append(meta,select,el('span'),inherit);show();container.append(row);return;
  }
  const [name,min,max,ref]=spacingFields[f],row=el('div',undefined,'spacingField'),meta=el('div',undefined,'spacingFieldMeta'),label=el('span',name,'spacingFieldName'),range=el('input'),number=el('input'),hint=el('small',undefined,'spacingFieldHint'),valueBox=el('div',undefined,'spacingValueBox'),unit=moduleFields[f]?.[4]||'px';
  range.type='range';range.min=min;range.max=max;range.step=spacingIntegerFields.has(f)?1:0.1;range.setAttribute('aria-label',name+'滑块');number.type='number';number.min=min;number.max=max;number.step=spacingIntegerFields.has(f)?1:0.1;number.setAttribute('aria-label',name+' '+unit);valueBox.append(number,el('span',unit));
  function paintRange(){range.style.setProperty('--range-fill',Math.max(0,Math.min(100,(Number(range.value)-min)/(max-min)*100))+'%');}
  const actual=el('small','实际：等待预览测量','spacingActualValue');
  let editing=false;
  function showMeasurement(){
   const m=measurements[f],actualUnit=moduleFields[f]?.[4]||'px';
   actual.textContent=m?'实际：'+m.min+(m.max!==m.min?'–'+m.max:'')+' '+actualUnit:'实际：当前预览无对应元素';
   if(f==='cardHeight'&&!editing&&!Object.hasOwn(draft,key(f))){const r=spacingEffectiveResolved(values(),spacingDevice,spacingScope,f);if(r.value===0||r.value===null){const n=m?.max;if(Number.isFinite(n)){range.value=String(Math.min(max,Math.max(min,n)));number.value=String(n);paintRange();}hint.textContent=(r.source&&!r.builtin&&r.source!==spacingScope?'继承 · ':'')+'自动高度 · 0 恢复自动';}}
  }
  measuredFields.set(f,showMeasurement);
  const inherit=button('继承',()=>{stage(changesFor(f,null));show();drawPreview();},'spacingInheritButton');inherit.title='取消独立设置并继承上级或原样式';
  function show(){
   const currentValues=values(),own=currentValues[key(f)],r=spacingEffectiveResolved(currentValues,spacingDevice,spacingScope,f),custom=own!==null&&own!==undefined;
   const current=r.value;range.value=String(current??min);number.value=current===null?'':String(Number(Number(current).toFixed(1)));paintRange();row.dataset.custom=String(custom);inherit.disabled=!custom;
   hint.textContent=custom?'独立设置':r.value!==null?(r.builtin?'默认 · ':'继承 ')+spacingPages[r.source].label.trim():'未配置 · 等待测量';
   if(f==='tableRowMaxHeight'&&current===0)hint.textContent+=' · 不限高度';
   if(measurements[f])showMeasurement();
  }
  function save(n){const integer=spacingIntegerFields.has(f),valid=integer?Number.isInteger(n):Number.isFinite(n)&&Math.abs(n*10-Math.round(n*10))<1e-7;if(!valid||n<min||n>max){show();drawPreview();notice(integer?'请输入 '+min+' 至 '+max+' 的整数':'请输入 '+min+' 至 '+max+'，最多一位小数',true);return;}const changes=changesFor(f,n);stage(changes);show();drawPreview();}
  range.oninput=()=>{editing=true;stage(changesFor(f,Number(range.value)));number.value=range.value;paintRange();hint.textContent='预览 · '+spacingFormat(f,Number(range.value));drawPreview();};
  range.onchange=()=>{editing=false;save(Number(range.value));};number.onfocus=()=>{editing=true;};number.onblur=()=>{editing=false;};number.onchange=()=>{editing=false;save(number.value===''?NaN:Number(number.value));};
  meta.append(label,hint,actual);row.append(meta,range,valueBox,inherit);show();container.append(row);
 }
 if(!visibleFields.length)list.append(el('p','当前范围没有此类独立参数，可切换到其他页面。','spacingEmpty'));
 const grouped=new Set();
 for(const g of spacingFieldGroups){
  const keys=g.fields.filter(f=>visibleFields.includes(f));if(!keys.length)continue;
  const group=el('section',undefined,'spacingFieldGroup'),head=sectionHead(g.label,g.description),body=el('div',undefined,'spacingFieldGroupBody');group.append(head,fold(group,'group.'+g.fields[0],head,body));for(const f of keys){addField(f,body);grouped.add(f);}list.append(group);
 }
 const remaining=visibleFields.filter(f=>!grouped.has(f));if(remaining.length){const group=el('section',undefined,'spacingFieldGroup'),head=sectionHead('其他参数'),body=el('div',undefined,'spacingFieldGroupBody');group.append(head,fold(group,'group.other',head,body));for(const f of remaining)addField(f,body);list.append(group);}
 editor.append(preview,left);workBody.append(editor);
 const tools=el('section',undefined,'spacingManagement');tools.setAttribute('data-layout-management','unified');
 const managementBody=el('div',undefined,'spacingManagementBody');
 const local=el('div',undefined,'spacingManagementCard'),copy=el('div',undefined,'spacingManagementCard');
 const localHead=sectionHead('当前范围独立方案'),localBody=el('div',undefined,'spacingFoldBody systemPrefBody');local.append(localHead,localBody);
 const slots=el('select');slots.setAttribute('aria-label','当前范围独立方案');
 const pageSlotLabel=i=>{const p=spacingPageProfile(spacingRead(),spacingDevice,spacingScope,i),name=p?.saved?.name;return (spacingProfileNameValid(name)?name:'方案 '+i)+(p?p.legacy?' · 旧版模板':' · 已保存':' · 未保存');};
 for(let i=1;i<=3;i++)opt(slots,String(i),pageSlotLabel(i));slots.value=spacingLocalSlot;slots.onchange=()=>{spacingLocalSlot=slots.value;syncLocal();};
 const applyLocal=button('应用',()=>{const p=spacingPageProfile(spacingRead(),spacingDevice,spacingScope,slots.value);if(!p){notice('该范围尚未保存方案');return;}apply(spacingPageApply(spacingDevice,spacingScope,p));},'primary');
 function syncLocal(){const profile=spacingPageProfile(spacingRead(),spacingDevice,spacingScope,slots.value);applyLocal.disabled=!profile;renameLocal.disabled=!profile;}
 const localBar=el('div',undefined,'spacingControlBar');
  const saveLocal=button('保存',async()=>{
   const slot=slots.value,k=spacingPageProfileKey(spacingDevice,spacingScope,slot),existing=spacingPageProfile(spacingRead(),spacingDevice,spacingScope,slot),snapshot=spacingPageSnapshot(values(),spacingDevice,spacingScope);
   if(!await uiConfirm('仅保存当前设备、当前设置范围到「'+(existing?.saved?.name||'方案 '+slot)+'」？不会覆盖其他页面或全局方案。',{title:'保存独立布局',confirmText:'保存'}))return;
   if(existing?.saved?.name)snapshot.name=existing.saved.name;
   spacingSave({[k]:snapshot});slots.selectedOptions[0].textContent=pageSlotLabel(slot);syncLocal();
  });
  const renameLocal=button('重命名',async()=>{
   const slot=slots.value,k=spacingPageProfileKey(spacingDevice,spacingScope,slot),profile=spacingPageProfile(spacingRead(),spacingDevice,spacingScope,slot);if(!profile)return;
   const current=profile.saved.name||'方案 '+slot,name=await uiPrompt('布局方案名称',current,{title:'重命名独立布局',confirmText:'保存',maxLength:24});if(name===null)return;
   const clean=name.trim();if(!spacingProfileNameValid(clean)){notice('名称不能为空，最多24个字符，且不能包含控制字符',true);return;}
   const duplicate=[1,2,3].filter(n=>String(n)!==slot).some(n=>{const other=spacingPageProfile(spacingRead(),spacingDevice,spacingScope,n);return other?.saved?.name?.toLocaleLowerCase()===clean.toLocaleLowerCase();});
   if(duplicate){notice('当前范围已有同名方案，请使用其他名称',true);return;}
   spacingSave({[k]:{...profile.saved,name:clean}});slots.selectedOptions[0].textContent=pageSlotLabel(slot);syncLocal();notice('布局方案已重命名');
  });
  localBar.append(slots,saveLocal,renameLocal,applyLocal);localBody.append(localBar);syncLocal();
 const manual=el('div',undefined,'spacingManagementCard'),manualHead=sectionHead('手动全局布局','一次保存所有页面和模块布局，包含电脑端和移动端。'),manualBody=el('div',undefined,'spacingFoldBody systemPrefBody'),manualBar=el('div',undefined,'spacingControlBar'),manualSlots=el('select');
 manual.setAttribute('data-layout-card','manual-global');manual.append(manualHead,manualBody);manualSlots.setAttribute('aria-label','手动全局布局');
 function manualSaved(){const saved=spacingRead()[spacingGlobalProfileKey(manualSlots.value)];return spacingObject(saved)?saved:null;}
 function manualLabel(i){const saved=spacingRead()[spacingGlobalProfileKey(i)];return (saved?.name||'全局方案 '+i)+(spacingObject(saved)?' · 已保存':' · 未保存');}
 for(let i=1;i<=3;i++)opt(manualSlots,String(i),manualLabel(i));manualSlots.value=spacingGlobalSlot;
 function syncManual(){manualApply.disabled=manualRename.disabled=!manualSaved();}
 manualSlots.onchange=()=>{spacingGlobalSlot=manualSlots.value;syncManual();};
 const manualSave=button('保存整套布局',async()=>{
  const k=spacingGlobalProfileKey(manualSlots.value),old=manualSaved();if(!await uiConfirm('保存当前所有页面和模块布局？原方案将被覆盖。',{title:'保存手动全局布局',confirmText:'保存'}))return;
  const snapshot=spacingGlobalSnapshot(values());if(old?.name)snapshot.name=old.name;
  spacingSave({[k]:snapshot});manualSlots.selectedOptions[0].textContent=manualLabel(manualSlots.value);syncManual();notice('整套布局已保存');
 });
 const manualRename=button('重命名',async()=>{
  const saved=manualSaved();if(!saved)return;const name=await uiPrompt('布局方案名称',saved.name||'全局方案 '+manualSlots.value,{title:'重命名手动全局布局',confirmText:'保存',maxLength:24});if(name===null)return;
  const clean=name.trim();if(!spacingProfileNameValid(clean)||[1,2,3].some(i=>String(i)!==manualSlots.value&&spacingRead()[spacingGlobalProfileKey(i)]?.name?.toLocaleLowerCase()===clean.toLocaleLowerCase())){notice('名称无效或已重复，最多24个字符',true);return;}
  spacingSave({[spacingGlobalProfileKey(manualSlots.value)]:{...saved,name:clean}});manualSlots.selectedOptions[0].textContent=manualLabel(manualSlots.value);syncManual();
 });
 const manualApply=button('应用整套布局',async()=>{const saved=manualSaved();if(!saved||!await uiConfirm('应用整套布局？将覆盖所有页面当前的手动参数，保留其他已保存方案。',{title:'应用手动全局布局',confirmText:'应用'}))return;spacingDiscardDrafts();apply(spacingGlobalApply(spacingRead(),saved));notice('已应用整套布局');},'primary');
 manualBar.append(manualSlots,manualSave,manualRename,manualApply);manualBody.append(manualBar);syncManual();
 const copyHead=sectionHead('复制布局'),copyBody=el('div',undefined,'spacingFoldBody systemPrefBody');copy.append(copyHead,copyBody);
 const copies=el('div',undefined,'spacingControlBar'),dest=el('select');dest.setAttribute('aria-label','复制目标页面');
 for(const [v,p] of Object.entries(spacingPages))if(v!==spacingScope&&v!=='global'&&spacingIsPage(v))opt(dest,v,p.label);
 copies.append(dest,button('复制到此页面',async()=>{
  const t=dest.value;if(!t||!await uiConfirm('复制到「'+spacingPages[t].label.trim()+'」？仅覆盖共同支持的自定义字段。',{title:'复制布局',confirmText:'复制'}))return;
  const sourceValues=values(),changes={};for(const f of fields)if(spacingPages[t].fields.includes(f)){const n=spacingEffectiveResolved(sourceValues,spacingDevice,spacingScope,f).value;if(n!==null)changes[spacingKey(spacingDevice,t,f)]=n;}
  if(Object.keys(changes).length){const targetDraft=spacingDraftFor(spacingDevice,t);for(const k of Object.keys(changes))delete targetDraft[k];apply(changes);}else notice('没有可复制的自定义参数');
 }));copyBody.append(copies);
 const restore=el('div',undefined,'spacingManagementCard');restore.setAttribute('data-layout-card','restore');
 const restoreHead=sectionHead('恢复全部布局默认','清除电脑端及移动端的自定义间距、模块布局、页面方案和手动全局方案；其他系统设置不受影响。'),restoreBody=el('div',undefined,'spacingFoldBody systemPrefBody spacingRestoreActions');
 restore.append(restoreHead,restoreBody);
 restoreBody.append(button('全部恢复',async()=>{if(await uiConfirm('清除电脑端及移动端的全部自定义间距、模块布局、页面方案和手动全局方案？其他系统设置不受影响。',{title:'恢复默认',confirmText:'恢复',tone:'warning'})){spacingDiscardDrafts();apply(Object.fromEntries(Object.keys(spacingRead()).map(k=>[k,null])));}},'danger'));
 local.hidden=spacingScope==='global';managementBody.append(local,manual,copy,restore);tools.append(managementBody);workBody.append(tools);panel.append(workspace);
 mount.append(panel);spacingStatusUpdate();drawPreview();
}
window.addEventListener('ipSharedDisplayLoaded',()=>{spacingMigrateCompactSidebar();spacingEnsureCompactDefault();spacingRefresh();if(activeView==='settings'&&activeSetting==='layout')renderSpacingPreferences();});
