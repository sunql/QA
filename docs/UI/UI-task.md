

# Easy AI Plat 前端 UI 升级开发任务 V1.0

## 一、开发目标

基于 QA-System 当前 React 18、TypeScript、Ant Design 5、Zustand 和 React Router 前端工程，完成 Easy AI Plat 企业级科技风 UI 升级。

本次重点建设统一主题、悬浮式双层侧边栏、动态菜单适配、响应式布局及公共组件。

## 二、开发约束

1. 不更换前端技术框架，不引入新的大型 UI 组件库。
    
2. 不修改现有业务 API、数据库结构及业务处理逻辑。
    
3. 保留现有后端动态菜单和权限管理机制。
    
4. 不增加静态兜底菜单，不硬编码角色权限。
    
5. 保留现有路由、国际化、品牌配置和主题切换能力。
    
6. 保留 /chat 默认入口。
    
7. 保留现有 AI 问答、会话恢复、流式输出和用户切换清理机制。
    
8. 内部工程及部署标识继续使用 QA-System。
    

## 三、第一阶段开发内容

### 任务01：源码基线检查

记录当前 Git commit，检查 AppLayout、ThemedRoot、theme、menuConfig、authStore、brandingStore、App.tsx 及相关测试。

整理全部当前路由、菜单配置、权限标识及页面布局差异。

### 任务02：主题体系升级

在现有 tokens.ts 基础上实现科技蓝主题。

默认浅色工作区，深色侧边栏；保留完整暗色主题。

统一 CSS 变量、Ant Design Token、图表色板和组件圆角。

优化 cssVariables.ts，避免覆盖 documentElement 的其他内联样式。

### 任务03：全局布局重构

保留 AppLayout.tsx 入口，拆分 AppShell、FloatingSidebar、ModuleRail、SecondaryNav、TopBar、UserDock、PageWorkspace 等组件。

采用16px外部留白、20px侧边栏圆角、72px一级图标轨、240px二级菜单面板。

菜单区域独立滚动，底部用户区固定。

### 任务04：动态菜单适配

继续使用 fetchMenuConfig() 获取后端授权菜单。

一级模块对应 MenuSection，二级菜单对应 section.children。

保留 code、labelKey、iconCode、sortOrder、permissionCode、roles 和 path。

完善最长路径匹配、路径边界匹配、深层路由归属及用户切换处理。

### 任务05：折叠及响应式

新增 layoutStore，仅持久化用户布局偏好。

支持固定展开、72px纯图标模式、悬停临时展开和移动端 Drawer。

展开动画220ms，文字淡入延迟80ms。

支持键盘操作、Esc关闭、焦点管理及减少动画模式。

### 任务06：品牌统一

通过现有 brandingStore 和系统配置统一产品名称为 Easy AI Plat。

调整默认品牌、Logo、登录页及浏览器标题。

不得批量替换内部部署名称。

### 任务07：测试

更新现有 AppLayout、主题、CSS变量及品牌测试。

增加动态菜单、路由高亮、用户切换、权限回归及响应式测试。

完成 npm run test、npm run build 和必要的 Playwright 验证。

## 四、开发顺序

先完成主题 Token 和全局布局，再完成动态菜单适配及响应式交互，最后完成品牌和页面回归测试。

第一阶段不得大规模重写业务页面。

## 五、交付要求

1. 提交独立 Git 分支。
    
2. 提供新增及修改文件清单。
    
3. 提供组件架构和设计变量说明。
    
4. 提供菜单及权限兼容性检查结果。
    
5. 提供不同分辨率的界面截图。
    
6. 提供测试结果和已知问题。
    
7. 提供部署及回滚说明。
    

所有新增功能必须经过实际源码检查和编译测试，不得将设计示例直接视为已经验证的生产代码。