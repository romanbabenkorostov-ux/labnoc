using System;
using System.IO;
using System.IO.Compression;
using System.Text;
using System.Xml;
using System.Xml.Linq;
using System.Linq;
using System.Collections.Generic;
using System.Globalization;
using System.Runtime.InteropServices;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using System.Drawing;

class FieldLab : Form {
    const string Demo = "ДЕМО · синтетические данные";
    const string Product = "ЛабНОЦ · Полевые опыты";
    static string Home = AppDomain.CurrentDomain.BaseDirectory;
    static JavaScriptSerializer Json = new JavaScriptSerializer { MaxJsonLength = 16000000 };
    static string Id() { return Guid.NewGuid().ToString(); }
    static string H(string s) { return System.Net.WebUtility.HtmlEncode(s); }
    static string Q(string s) { return "'" + s.Replace("'", "''") + "'"; }
    static string Today() { return DateTime.Today.ToString("yyyy-MM-dd"); }
    static bool DateOk(string s) {
        DateTime date;
        return DateTime.TryParseExact(s, "yyyy-MM-dd", CultureInfo.InvariantCulture, DateTimeStyles.None, out date);
    }
    const string Sqlite = "winsqlite3.dll";
    [DllImport(Sqlite, CharSet=CharSet.Unicode, ExactSpelling=true)] static extern int sqlite3_open16(string file, out IntPtr db);
    [DllImport(Sqlite)] static extern int sqlite3_close(IntPtr db);
    [DllImport(Sqlite)] static extern IntPtr sqlite3_errmsg16(IntPtr db);
    [DllImport(Sqlite)] static extern int sqlite3_exec(IntPtr db, byte[] sql, Callback fn, IntPtr state, out IntPtr error);
    [DllImport(Sqlite)] static extern void sqlite3_free(IntPtr ptr);
    delegate int Callback(IntPtr p, int n, IntPtr values, IntPtr names);
    static string Sql(string path, string sql) {
        IntPtr db;
        int rc = sqlite3_open16(path, out db);
        try {
            if (rc != 0) throw new IOException("Не удалось открыть базу.");
            string result = null;
            Callback collect = delegate(IntPtr p,int n,IntPtr values,IntPtr names) {
                IntPtr value = Marshal.ReadIntPtr(values);
                int len=0;
                while (Marshal.ReadByte(value,len)!=0) len++;
                byte[] bytes = new byte[len];
                Marshal.Copy(value, bytes, 0, len);
                result=Encoding.UTF8.GetString(bytes);
                return 0;
            };
            IntPtr error;
            rc=sqlite3_exec(db, Encoding.UTF8.GetBytes("PRAGMA trusted_schema=OFF; "+sql+"\0"), collect, IntPtr.Zero, out error);
            if (rc!=0) {
                sqlite3_free(error);
                throw new IOException("SQLite: "+Marshal.PtrToStringUni(sqlite3_errmsg16(db)));
            }
            return result;
        } finally { sqlite3_close(db); }
    }
    public class Project {
        public string profile="labnoc.field/1", experiment=Id(), site=Id(), plot=Id(), subject=Id();
        public bool demo;
        public string title="", hypothesis="", place="", area="", target="", latitude="", longitude="", date=Today(), conclusion="";
        public string[][] methods={}, equipment={}, results={};
    }
    // Last column holds a stable row identity. References are kept separately from labels.
    static string[] M={"Код","Методика","Как измерять","Показатель","Единица","UUID"};
    static string[] E={"Организация","Прибор","Инв. номер","Дата (если иная)","Подтверждено (да)","UUID организации","UUID"};
    static string[] R={"Вариант","Проба","Повтор","Код метода","Вид","Значение","Источник / причина","Дата","UUID метода","UUID"};
    static string[] K={"измерено","расчёт","пропуск","текст","демо"};
    static Project Sample() {
        Project p=new Project { demo=true,title="Учебный участок",hypothesis="Различается ли влажность?",place="Условное поле",area="А1",target="Почва 0–10 см",date="2026-06-01",conclusion="По одной пробе сравнение невозможно." };
        p.methods=new[]{new[]{"М1","Учебный метод","Записать показание","Влажность","%",Id()}};
        p.equipment=new[]{new[]{"Учебный центр","Датчик","ДЕМО-1","","да",Id(),Id()}};
        p.results=new[]{new[]{"Контроль","П1","1","М1","демо","0","Пример",p.date,p.methods[0][5],Id()},
                        new[]{"Вариант Б","П2","1","М1","пропуск","","Нет пробы",p.date,p.methods[0][5],Id()}};
        return p;
    }
    static void Check(bool ok,string message) { if(!ok) throw new InvalidDataException(message); }
    static string Encode(Project p) { return Json.Serialize(p); }
    static void Create(string file,Project p) {
        using(File.Open(file,FileMode.CreateNew,FileAccess.Write)) {}
        Sql(file,"BEGIN; CREATE TABLE field_project(version INTEGER PRIMARY KEY CHECK(version=1),demo INTEGER NOT NULL CHECK(demo IN (0,1)),document TEXT NOT NULL); INSERT INTO field_project VALUES(1,"+(p.demo?1:0)+","+Q(Encode(p))+"); COMMIT;");
    }
    static string Read(string path) {
        Check(File.Exists(path),"Файл не найден.");
        var doc=Sql(path,"SELECT document FROM field_project WHERE version=1");
        Check(doc!=null,"Выберите базу полевого опыта.");
        return doc;
    }
    static double Num(string s) {
        double n;
        Check(double.TryParse(s.Replace(',','.'),NumberStyles.Float,CultureInfo.InvariantCulture,out n) && !double.IsInfinity(n) && !double.IsNaN(n),"Проверьте число: "+s);
        return n;
    }
    static void Validate(Project p) {
        Check(p.profile=="labnoc.field/1" && p.title.Trim()!="" && DateOk(p.date),"Укажите название и дату ГГГГ-ММ-ДД.");
        if(p.latitude!="" || p.longitude!="") Check(Math.Abs(Num(p.latitude))<=90 && Math.Abs(Num(p.longitude))<=180,"Проверьте координаты WGS84.");
        var ids=new HashSet<Guid>();
        foreach(string id in new[]{p.experiment,p.site,p.plot,p.subject}.Concat(p.methods.Concat(p.equipment).Concat(p.results).Select(x=>x.Last())))
            Check(ids.Add(Guid.Parse(id)),"Повтор UUID.");
        var keys=new HashSet<string>();
        var methods=new Dictionary<string,string>();
        foreach(var m in p.methods) {
            Check(m.Take(5).All(x=>x!="") && !methods.ContainsKey(m[0]),"Заполните методику и задайте уникальный код.");
            methods.Add(m[0],m[5]);
        }
        var orgs=new Dictionary<string,string>();
        foreach(var e in p.equipment) if(e[5]!="" && !orgs.ContainsKey(e[0]) && !orgs.ContainsValue(e[5])) orgs.Add(e[0],e[5]);
        var units=new HashSet<string>();
        foreach(var e in p.equipment) {
            Check(e.Take(3).All(x=>x!="") && (e[3]=="" || DateOk(e[3])) && e[4].ToLowerInvariant()=="да","Заполните прибор и подтвердите принадлежность на дату словом «да».");
            Check(units.Add(e[0]+"\n"+e[2]),"Повтор инвентарного номера в организации.");
            if(!orgs.ContainsKey(e[0])) orgs.Add(e[0],e[5]=="" || orgs.ContainsValue(e[5])?Id():e[5]);
            e[5]=orgs[e[0]];
        }
        foreach(var r in p.results) {
            Check(r.Take(4).All(x=>x!="") && methods.ContainsKey(r[3]),"Укажите вариант, пробу, повтор и код существующей методики.");
            Check(r[8]=="" || r[8]==methods[r[3]],"Изменилась связь с методикой. Проверьте код.");
            r[8]=methods[r[3]];
            Check(keys.Add(Key(r)),"Задвоена строка замера. Проверьте повтор.");
            Check(K.Contains(r[4]) && r[6]!="" && DateOk(r[7]),"Укажите вид, источник или причину и дату результата.");
            Check(p.demo || r[4]!="демо","Демо запрещено в рабочем опыте.");
            Check((r[4]=="пропуск")== (r[5]==""),"Только для пропуска оставьте значение пустым.");
            if(r[4]!="пропуск" && r[4]!="текст") Num(r[5]);
        }
    }
    Project project;
    string file, original, baseline;
    bool readOnly;
    TabControl tabs=new TabControl {Dock=DockStyle.Fill};
    List<TextBox> fields=new List<TextBox>();
    DataGridView methods, equipment, results;
    Label head=new Label {Dock=DockStyle.Top,Height=46,BackColor=Color.FromArgb(21,80,68),ForeColor=Color.White,TextAlign=ContentAlignment.MiddleLeft,Padding=new Padding(12,0,0,0)};
    FlowLayoutPanel bar=new FlowLayoutPanel {Dock=DockStyle.Top,Height=52,AutoScroll=true};
    Button ButtonFor(string title,Action action) {
        Button b=new Button {Text=title,AutoSize=true,Padding=new Padding(5,3,5,3),FlatStyle=FlatStyle.System};
        b.Click+=(s,e)=>{try {action();}catch(Exception ex){MessageBox.Show(this,ex.Message,Product);}};
        return b;
    }
    TabPage Page(string title,string hint) {
        TabPage page=new TabPage(title) {BackColor=Color.White,Padding=new Padding(10)};
        tabs.TabPages.Add(page);
        page.Controls.Add(new Label {Text=hint,Dock=DockStyle.Top,Height=65,ForeColor=Color.FromArgb(21,80,68)});
        return page;
    }
    void Fields(TabPage page,params string[] labels) {
        var list=new TableLayoutPanel {Dock=DockStyle.Fill,ColumnCount=2,AutoScroll=true};
        list.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute,210));
        list.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,100));
        foreach(string name in labels) {
            var box=new TextBox {Dock=DockStyle.Top,AccessibleName=name,Multiline=labels.Length==1,Height=labels.Length==1?220:30};
            list.Controls.Add(new Label {Text=name,AutoSize=true,Margin=new Padding(3,6,3,3)});
            list.Controls.Add(box);
            fields.Add(box);
        }
        page.Controls.Add(list); list.BringToFront();
    }
    DataGridView Grid(TabPage page,string[] headers,int count) {
        var grid=new DataGridView {Dock=DockStyle.Fill,BackgroundColor=Color.White,AutoSizeColumnsMode=DataGridViewAutoSizeColumnsMode.Fill,RowHeadersWidth=30};
        foreach(string key in headers) {
            var c=new DataGridViewTextBoxColumn {HeaderText=key,MinimumWidth=104,SortMode=DataGridViewColumnSortMode.NotSortable};
            c.Visible=grid.ColumnCount<count;
            grid.Columns.Add(c);
        }
        grid.RowTemplate.Height=32;
        grid.ColumnHeadersHeightSizeMode=DataGridViewColumnHeadersHeightSizeMode.AutoSize;
        page.Controls.Add(grid); grid.BringToFront();
        return grid;
    }
    FieldLab() {
        Text=Product; Font=new Font("Segoe UI",11); Width=1120; Height=750; MinimumSize=new Size(780,570);
        StartPosition=FormStartPosition.CenterScreen;
        Controls.Add(tabs); Controls.Add(bar); Controls.Add(head);
        Fields(Page("1  Паспорт","Что проверяете и где? Один файл соответствует одному опыту на участке. Сохраните черновик с названием и датой. Координаты укажите в десятичных градусах."),
               "Название","Гипотеза","Площадка","Участок","Объект наблюдения","Широта","Долгота","Дата ГГГГ-ММ-ДД");
        methods=Grid(Page("2  Методики","Как получаете результат? Введите свой код, например М1. В графе «Как измерять» укажите условия и порядок работы. Используйте тот же код на шаге 4."),M,5);
        equipment=Grid(Page("3  Приборы","Чем измеряете? Каждый прибор занимает одну строку. По умолчанию действует дата опыта. Впишите «да» после проверки принадлежности на эту дату."),E,5);
        var page=Page("4  Результаты","Что получили? Виды: измерено, расчёт, текст, пропуск. Укажите дату ГГГГ-ММ-ДД. Для пропуска оставьте значение пустым и поясните причину. Ноль запишите цифрой.");
        results=Grid(page,R,8);
        var buttons=new FlowLayoutPanel {Dock=DockStyle.Bottom,Height=54};
        buttons.Controls.Add(ButtonFor("Выдать XLSX",()=>{var p=Collect();Validate(p);Output("xlsx",x=>Workbook(x,p));}));
        buttons.Controls.Add(ButtonFor("Добавить из XLSX",Import));
        page.Controls.Add(buttons); buttons.BringToFront();
        Fields(Page("5  Вывод","Что можно заключить по результатам? Укажите обоснование, ограничения и автора. Сохраните опыт. Отчёт HTML открывается без сети, JSON сохраняет связи и UUID."),"Вывод и автор");
        bar.Controls.Add(ButtonFor("Новый опыт",()=>{if(LeaveOk()) Bind(new Project(),null,false);}));
        bar.Controls.Add(ButtonFor("Открыть",()=>{if(LeaveOk()) using(var d=new OpenFileDialog{Filter="Опыт|*.sqlite"}) if(d.ShowDialog()==DialogResult.OK) Open(d.FileName);}));
        bar.Controls.Add(ButtonFor("Демо",()=>{if(LeaveOk())Open(Path.Combine(Home,"demo.sqlite"));}));
        bar.Controls.Add(ButtonFor("Сохранить",SaveProject));
        bar.Controls.Add(ButtonFor("Далее →",()=>{if(tabs.SelectedIndex<4) tabs.SelectedIndex++; else SaveProject();}));
        bar.Controls.Add(ButtonFor("Отчёт HTML",()=>{var p=Collect();Validate(p);Output("html",x=>Report(x,p));}));
        bar.Controls.Add(ButtonFor("Данные JSON",()=>{var p=Collect();Validate(p);Output("json",x=>File.WriteAllText(x,Encode(p)));}));
        bar.Controls.Add(ButtonFor("Помощь",()=>System.Diagnostics.Process.Start(Path.Combine(Home,"start.html"))));
        FormClosing+=(s,e)=>{e.Cancel=!LeaveOk();};
        Bind(new Project(),null,false);
    }
    bool LeaveOk() {
        return Encode(Collect())==baseline || MessageBox.Show("Отменить несохранённые изменения?","Полевой опыт",MessageBoxButtons.YesNo)==DialogResult.Yes;
    }
    void Open(string path) {
        string doc=Read(path);
        var p=Json.Deserialize<Project>(doc);
        Check(p.profile=="labnoc.field/1","Неверный профиль.");
        if(p.title!="") Validate(p);
        if(p.experiment=="" && !p.demo) {Bind(new Project(),null,false);return;}
        Bind(p,path,p.demo); original=doc;
    }
    static void Fill(DataGridView grid,string[][] rows) {
        grid.Rows.Clear();
        foreach(var row in rows) grid.Rows.Add(row.Cast<object>().ToArray());
    }
    void Bind(Project p,string path,bool demo) {
        project=p; file=path; readOnly=demo; original=Encode(p);
        head.Text=(demo?Demo+" · только чтение":Product)+"    /    "+(file??"Начните с паспорта или откройте демо");
        int i=0;
        foreach(var s in new[]{p.title,p.hypothesis,p.place,p.area,p.target,p.latitude,p.longitude,p.date,p.conclusion}) {
            fields[i].Text=s;fields[i++].ReadOnly=demo;
        }
        foreach(var g in new[]{methods,equipment,results}) {g.ReadOnly=demo;g.AllowUserToAddRows=!demo;g.AllowUserToDeleteRows=!demo;}
        Fill(methods,p.methods);Fill(equipment,p.equipment);Fill(results,p.results);
        tabs.SelectedIndex=0;
        baseline=Encode(Collect());
    }
    static string[][] Rows(DataGridView grid) {
        grid.EndEdit();
        var rows=new List<string[]>();
        foreach(DataGridViewRow row in grid.Rows) if(!row.IsNewRow) {
            var id=row.Cells[grid.ColumnCount-1];
            if(id.Value==null) id.Value=Id();
            rows.Add(row.Cells.Cast<DataGridViewCell>().Select(c=>Convert.ToString(c.Value).Trim()).ToArray());
        }
        return rows.ToArray();
    }
    Project Collect() {
        var p=Json.Deserialize<Project>(Encode(project));
        var s=fields.Select(x=>x.Text.Trim()).ToArray();
        p.title=s[0]; p.hypothesis=s[1];p.place=s[2];p.area=s[3];p.target=s[4];p.latitude=s[5];p.longitude=s[6];p.date=s[7];p.conclusion=s[8];
        p.methods=Rows(methods);p.equipment=Rows(equipment);p.results=Rows(results);
        return p;
    }
    void Output(string ext,Action<string> write) {
        using(var d=new SaveFileDialog {Filter=ext+"|*."+ext,FileName=(readOnly?"DEMO-":"")+"field."+ext,AddExtension=true}) {
            if(d.ShowDialog()!=DialogResult.OK) return;
            Check(Path.GetExtension(d.FileName).ToLowerInvariant()=="."+ext,"Проверьте расширение.");
            write(d.FileName);
        }
    }
    void SaveProject() {
        Check(!readOnly,"Демо доступно для чтения. Выберите «Новый опыт».");
        var p=Collect();Validate(p);
        if(file==null) {
            Output("sqlite",x=>{Create(x,p); Bind(p,x,false);});
        } else {
            Check(File.Exists(file),"База перемещена.");
            var next=Encode(p);
            Check(Sql(file,"BEGIN IMMEDIATE; UPDATE field_project SET document="+Q(next)+" WHERE version=1 AND demo=0 AND document="+Q(original)+"; SELECT changes(); COMMIT;")=="1","Файл изменён. Откройте актуальную версию.");
            int tab=tabs.SelectedIndex;
            Bind(p,file,false);tabs.SelectedIndex=tab;
        }
    }
    static XNamespace ns="http://schemas.openxmlformats.org/spreadsheetml/2006/main";
    const string rel="http://schemas.openxmlformats.org/officeDocument/2006/relationships";
    static void Part(ZipArchive z,string name,string xml) {
        using(var w=new StreamWriter(z.CreateEntry(name).Open())) w.Write(xml);
    }
    static void Workbook(string path,Project p) {
        using(var z=ZipFile.Open(path,ZipArchiveMode.Create)) {
            Part(z,"[Content_Types].xml","<Types xmlns='http://schemas.openxmlformats.org/package/2006/content-types'><Default Extension='rels' ContentType='application/vnd.openxmlformats-package.relationships+xml'/><Override PartName='/xl/workbook.xml' ContentType='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml'/><Override PartName='/xl/worksheets/sheet1.xml' ContentType='application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml'/></Types>");
            string links="<Relationships xmlns='http://schemas.openxmlformats.org/package/2006/relationships'><Relationship Id='rId1' Type='"+rel;
            Part(z,"_rels/.rels",links+"/officeDocument' Target='xl/workbook.xml'/></Relationships>");
            Part(z,"xl/_rels/workbook.xml.rels",links+"/worksheet' Target='worksheets/sheet1.xml'/></Relationships>");
            Part(z,"xl/workbook.xml","<workbook xmlns='"+ns+"' xmlns:r='"+rel+"'><sheets><sheet name='Результаты' sheetId='1' r:id='rId1'/></sheets></workbook>");
            var data=new XElement(ns+"sheetData");
            var rows=new[]{new[]{p.demo?Demo:"field/1",p.experiment},R.Take(8).ToArray()}.Concat(p.results);
            int i=0;
            foreach(var r in rows) {
                i++;
                var row=new XElement(ns+"row",new XAttribute("r",i));
                for(int j=0;j<Math.Min(8,r.Length);j++)
                    row.Add(new XElement(ns+"c",new XAttribute("r",((char)(65+j)).ToString()+i),new XAttribute("t","inlineStr"),new XElement(ns+"is",new XElement(ns+"t",r[j]))));
                data.Add(row);
            }
            Part(z,"xl/worksheets/sheet1.xml",new XElement(ns+"worksheet",new XElement(ns+"cols",new XElement(ns+"col",new XAttribute("min",1),new XAttribute("max",8),new XAttribute("width",25),new XAttribute("customWidth",1))),data).ToString());
        }
    }
    static XElement Xml(ZipArchive z,string part) {
        var entry=z.GetEntry(part);
        Check(entry!=null && entry.Length<16000000,"Неверная или слишком большая книга.");
        using(var stream=entry.Open())
        using(var reader=XmlReader.Create(stream,new XmlReaderSettings { DtdProcessing=DtdProcessing.Prohibit,XmlResolver=null,MaxCharactersInDocument=16000000 }))
            return XElement.Load(reader);
    }
    static string Key(string[] r) { return Json.Serialize(new[]{r[0],r[1],r[2],r[3],r[7]}); }
    static void ImportRows(Project p,string path) {
        Check(!p.demo,"Откройте рабочий опыт.");
        var rows=p.results.ToList();
        using(var z=ZipFile.OpenRead(path)) {
            var shared=z.GetEntry("xl/sharedStrings.xml")==null?new string[0]:Xml(z,"xl/sharedStrings.xml").Elements(ns+"si").Select(x=>x.Value).ToArray();
            int i=0;
            foreach(var row in Xml(z,"xl/worksheets/sheet1.xml").Descendants(ns+"row")) {
                string[] r=Enumerable.Repeat("",10).ToArray();
                foreach(var c in row.Elements(ns+"c")) {
                    string address=(string)c.Attribute("r");
                    int n=address[0]-'A';
                    Check(n>=0 && n<8 && Char.IsDigit(address[1]) && c.Element(ns+"f")==null,"Проверьте столбцы A–H. Формулы замените значениями.");
                    string type=(string)c.Attribute("t");
                    Check(type!="e" && type!="b","Ошибка в ячейке "+address);
                    r[n]=(type=="s"?shared[int.Parse(c.Value)]:c.Value).Trim();
                    if(n==7 && (type==null || type=="n") && r[n]!="") r[n]=DateTime.FromOADate(Num(r[n])).ToString("yyyy-MM-dd");
                }
                i++;
                if(i==1) Check(r[0]=="field/1" && (r[1]==p.experiment || r[1]=="template"),"Демонстрационная или чужая книга.");
                else if(i==2) Check(r.Take(8).SequenceEqual(R.Take(8)),"Изменены заголовки.");
                else if(r.Any(x=>x!="")) {
                    var existing=rows.FirstOrDefault(x=>Key(x)==Key(r));
                    if(existing!=null) Check(existing.Take(8).SequenceEqual(r.Take(8)),"Конфликт повтора. Сверьте результат вручную.");
                    else {r[9]=Id();rows.Add(r);}
                }
            }
            Check(i>=2,"Отсутствует заголовок.");
        }
        p.results=rows.ToArray(); Validate(p);
    }
    void Import() {
        using(var d=new OpenFileDialog{Filter="Результаты|*.xlsx"}) if(d.ShowDialog()==DialogResult.OK) {
            var p=Collect();ImportRows(p,d.FileName);Fill(results,p.results);
            MessageBox.Show("Строк в опыте: "+p.results.Length+". Проверьте и сохраните.");
        }
    }
    static void Report(string path,Project p) {
        using(var w=new StreamWriter(path,false,Encoding.UTF8)) {
            w.Write("<!doctype html><meta charset=utf-8><title>ЛабНОЦ</title><style>body{font:18px Segoe UI;margin:5%;color:#184d40}th,td{padding:9px;border-bottom:1px solid #ccc;text-align:left}p{white-space:pre-wrap}</style>");
            w.Write("<h1>"+(p.demo?Demo+" · ":"")+H(p.title)+"</h1><p>"+H(p.experiment+" · "+p.date+"\n"+p.place+" · "+p.area+" · "+p.target+" · "+p.latitude+" "+p.longitude+"\n"+p.hypothesis)+"</p>");
            Action<string,string[],int,string[][]> table=(title,headers,n,rows)=>{
                w.Write("<h2>"+title+"</h2><table>");
                foreach(var r in new[]{headers}.Concat(rows)) w.Write("<tr>"+String.Join("",r.Take(n).Select(v=>"<td>"+H(v)+"</td>"))+"</tr>");
                w.Write("</table>");
            };
            table("Методики",M,5,p.methods);table("Приборы",E,5,p.equipment);table("Результаты",R,8,p.results);
            w.Write("<h2>Вывод и автор</h2><p>"+H(p.conclusion)+"</p>");
        }
    }
    static void Seed(string folder) {
        Project p=Sample();
        Create(Path.Combine(folder,"demo.sqlite"),p);
        Create(Path.Combine(folder,"empty.sqlite"),new Project{experiment="",site="",plot="",subject="",date=""});
        Workbook(Path.Combine(folder,"example-demo.xlsx"),p);
        Workbook(Path.Combine(folder,"template.xlsx"),new Project{experiment="template"});
        Report(Path.Combine(folder,"example-demo.html"),p);
    }
    static void Verify(string folder) {
        Directory.CreateDirectory(folder);
        using(var app=new FieldLab()) {
            app.Show();Application.DoEvents();
            app.Open(Path.Combine(Home,"demo.sqlite"));
            Check(app.readOnly && app.results.Rows.Count==2,"demo");
            app.Open(Path.Combine(Home,"empty.sqlite"));
            var p=app.Collect();
            Check(!p.demo && p.results.Length==0,"empty");
            p.title="Проверка";p.place="Поле";p.area="Б";p.target="Почва";p.hypothesis="Вопрос";p.conclusion="Наблюдение";
            var sample=Sample();
            p.methods=sample.methods;p.equipment=sample.equipment;p.results=sample.results;
            p.equipment=p.equipment.Concat(new[]{new[]{"Учебный центр 2","Датчик","ДЕМО-2","2026-06-02","да","",Id()}}).ToArray();
            p.results[0][4]="измерено";
            Validate(p);
            Check(p.equipment[0][5]!=p.equipment[1][5],"organisation");
            string book=Path.Combine(folder,"work.xlsx"),db=Path.Combine(folder,"work.sqlite");
            Workbook(book,p);p.results=new string[0][];
            ImportRows(p,book);ImportRows(p,book);
            Check(p.results.Length==2,"duplicate");
            try { ImportRows(p,Path.Combine(Home,"example-demo.xlsx")); throw new Exception("demo accepted"); }
            catch(InvalidDataException) {}
            Create(db,p);app.Open(db);app.fields[0].Text="Изменено";app.SaveProject();app.Open(db);
            var saved=app.Collect();
            Check(saved.experiment==p.experiment && saved.title=="Изменено" && saved.results[0][5]=="0" && saved.results[1][5]=="" && saved.equipment[0][6]==p.equipment[0][6],"reopen");
            Report(Path.Combine(folder,"report.html"),saved);
            File.WriteAllText(Path.Combine(folder,"data.json"),Encode(saved));
            app.Hide();
        }
    }
    [STAThread] static int Main(string[] args) {
        try {
            Application.EnableVisualStyles();
            if(args.Length==2 && args[0]=="--seed") Seed(args[1]);
            else if(args.Length==2 && args[0]=="--verify") Verify(args[1]);
            else Application.Run(new FieldLab());
            return 0;
        } catch(Exception ex) {
            if(args.Length==2) Console.Error.WriteLine(ex);
            else MessageBox.Show(ex.Message,Product);
            return 1;
        }
    }
}
