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

using Row = System.Collections.Generic.Dictionary<string,string>;

class FieldLab : Form {
    const string Demo = "ДЕМО · синтетические данные";
    const string Product = "LabNOC Field";
    static string Home = AppDomain.CurrentDomain.BaseDirectory;
    static JavaScriptSerializer Json = new JavaScriptSerializer { MaxJsonLength = 16000000 };
    static string Id() { return Guid.NewGuid().ToString(); }
    static string H(string s) { return System.Net.WebUtility.HtmlEncode(s); }
    static string Q(string s) { Check(s.IndexOf('\0')<0,"Недопустимый символ."); return "'" + s.Replace("'", "''") + "'"; }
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
    static void Sql(string path, string sql, Action<string[]> receive=null) {
        IntPtr db;
        int rc = sqlite3_open16(path, out db);
        try {
            if (rc != 0) throw new IOException("Не удалось открыть базу.");

            Callback collect = delegate(IntPtr p,int n,IntPtr values,IntPtr names) {
                if(receive==null) return 0;
                var row=new string[n];
                for(int i=0;i<n;i++) {
                    IntPtr value=Marshal.ReadIntPtr(values,i*IntPtr.Size);
                    int len=0;
                    if(value!=IntPtr.Zero) while(Marshal.ReadByte(value,len)!=0) len++;
                    if(len==0){ row[i]=""; continue; }
                    byte[] bytes=new byte[len];
                    Marshal.Copy(value,bytes,0,len);
                    row[i]=Encoding.UTF8.GetString(bytes);
                }
                receive(row);return 0;
            };
            IntPtr error;
            rc=sqlite3_exec(db, Encoding.UTF8.GetBytes("PRAGMA trusted_schema=OFF; PRAGMA foreign_keys=ON; "+sql+"\0"), collect, IntPtr.Zero, out error);
            if (rc!=0) {
                sqlite3_free(error);
                throw new IOException("SQLite: "+Marshal.PtrToStringUni(sqlite3_errmsg16(db)));
            }

        } finally { sqlite3_close(db); }
    }
    static void Check(bool ok,string message) { if(!ok) throw new InvalidDataException(message); }
    static double Num(string s) {
        double n;
        Check(double.TryParse(s.Replace(',','.'),NumberStyles.Float,CultureInfo.InvariantCulture,out n) && !double.IsInfinity(n) && !double.IsNaN(n),"Проверьте число: "+s);
        return n;
    }
    const string Profile="labnoc.field/2";
    static string[] K={"измерено","расчёт","пропуск","текст","демо"};
    class Table {
        public string key,title,question;
        public string[] cols,unique;
        public Dictionary<string,string> labels=new Row(),refs=new Row();
        public HashSet<string> optional=new HashSet<string>();
        public bool Child {get{return refs.ContainsKey("experiment");}}
        public bool Shared {get{return !Child && key!="experiment";}}
        public Table(string name,string label,string prompt,string keys,params string[] columns){
            key=name;title=label;question=prompt;
            unique=keys.Split(' ');
            labels["id"]="UUID";
            if(prompt!="" && name!="experiment"){labels["experiment"]="Опыт";refs["experiment"]="experiment";}
            foreach(var spec in columns) {
                var parts=spec.Split('|');
                string field=parts[0].TrimEnd('?');
                labels[field]=parts[1];
                if(parts[0].EndsWith("?")) optional.Add(field);
                if(parts.Length==3)refs[field]=parts[2];
            }
            cols=labels.Keys.ToArray();
        }
        public string Schema() {
            var fields=cols.Select(c=>c+" TEXT"+(c=="id"?" PRIMARY KEY NOT NULL CHECK(length(id)=36)":optional.Contains(c)?"":" NOT NULL CHECK(length(trim("+c+"))>0)")+
                (refs.ContainsKey(c)?" REFERENCES "+refs[c]+"(id) ON DELETE RESTRICT":"")).ToList();
            fields.Add("UNIQUE("+String.Join(",",unique)+")");
            if(key=="measurement") fields.Add("FOREIGN KEY(kind) REFERENCES result_kind(name)");
            if(key=="measurement") fields.Add("CHECK(kind IN ('измерено','расчёт','пропуск','текст','демо') AND ((kind='пропуск')=(reading IS NULL)))");
            if(Child)fields.Add("UNIQUE(experiment,id)");
            foreach(var fk in refs.Where(f=>f.Value=="sample" || f.Value=="variant" || f.Value=="plot" || f.Value=="protocol"))
                fields.Add("FOREIGN KEY(experiment,"+fk.Key+") REFERENCES "+fk.Value+"(experiment,id)");
            if(key=="instrument_use")fields.Add("CHECK(confirmed='да')");
            if(key=="plot" || key=="measurement")fields.Add("CHECK(CAST(number AS INTEGER)>0)");
            return "CREATE TABLE "+key+"("+String.Join(",",fields)+");"+
                String.Concat(refs.Keys.Select(c=>"CREATE INDEX ix_"+key+"_"+c+" ON "+key+"("+c+");"));
        }
    }
    static Table[] Tables={
        new Table("project","Проекты","","name","name|Проект"),
        new Table("organization","Организации","","name","name|Организация"),
        new Table("researcher","Исследователи","","name organization","name|Исследователь","organization|Организация|organization"),
        new Table("site","Участки","","name","name|Площадка и участок","lat?|Широта WGS84","lon?|Долгота WGS84"),
        new Table("soil","Почвы","","name","name|Почва"),
        new Table("horizon","Горизонты","","soil name","name|Горизонт, глубина","soil|Почва|soil"),
        new Table("crop","Культуры","","name","name|Культура"),
        new Table("unit","Единицы","","name","name|Обозначение"),
        new Table("indicator","Показатели","","name unit","name|Показатель","unit|Единица|unit"),
        new Table("method","Методики","","name","name|Код методики","description|Как измерять","indicator|Показатель|indicator"),
        new Table("instrument","Приборы","","organization inventory","name|Прибор","inventory|Инв. номер","organization|Организация учёта|organization"),
        new Table("experiment","Паспорт","Что вы хотите проверить?","project name","name|Название опыта","project|Проект|project","question?|Гипотеза","site?|Участок|site","horizon?|Горизонт|horizon","crop?|Культура|crop","researcher?|Ответственный|researcher","day?|Дата опыта","common_day?|Общая дата приборов","conditions?|Условия и среда"),
        new Table("variant","Варианты","Какие воздействия сравниваем?","experiment name","name|Вариант","intent?|Ожидаемый эффект"),
        new Table("plot","Делянки","Где заложены повторности опыта?","experiment name","name|Делянка","variant|Вариант|variant","number|Повторность опыта","lat?|Широта WGS84","lon?|Долгота WGS84"),
        new Table("activity","Мероприятия","Какие работы провели на делянках?","experiment name day plot","name|Мероприятие","day|Дата","plot|Делянка|plot"),
        new Table("protocol","Методы","Какие методики применяются?","experiment method","method|Методика|method"),
        new Table("instrument_use","Оборудование","Какие приборы использовали? Подтвердите владельца на дату работы.","experiment instrument","instrument|Прибор|instrument","organization|Владелец на дату|organization","day?|Уточнить дату","confirmed|Проверено (да)"),
        new Table("sample","Пробы","Где и когда взята проба?","experiment name","name|Код пробы","plot|Делянка|plot","day|Дата отбора","target|Объект наблюдения"),
        new Table("document","Документы","Какие документы описывают постановку?","experiment name","name|Имя файла","digest|SHA-256","bytes|Размер в байтах","description|Что описано"),
        new Table("measurement","Результаты","Что показали наблюдения? Для пропуска укажите причину вместо числа.","experiment sample protocol number day","sample|Проба|sample","protocol|Метод|protocol","number|Параллель №","kind|Вид","reading?|Значение","origin|Источник или причина","day|Дата замера"),
        new Table("conclusion","Выводы","Какой вывод следует из результатов?","experiment name","name|Вывод","author|Автор|researcher","basis|Основание","day|Дата")
    };
    static Table T(string key) {return Tables.Single(t=>t.key==key);}
    static string[] Steps=Tables.Where(t=>!t.Shared).Select(t=>t.key).ToArray();
    static Row NewRow(string key,params string[] values){
        var t=T(key);
        var r=t.cols.ToDictionary(c=>c,c=>"");
        r["id"]=Id();
        for(int i=0;i<values.Length;i++)r[t.cols[i+1]]=values[i];
        return r;
    }
    public class Bundle {
        public string profile=Profile, model="ODSES 4.1";
        public bool demo;
        public Dictionary<string,List<Row>> rows=Tables.ToDictionary(t=>t.key,t=>new List<Row>());
    }
    static void Create(string file,bool demo=false) {
        using(File.Open(file,FileMode.CreateNew,FileAccess.Write)) {}
        Sql(file,"BEGIN; CREATE TABLE library(version INTEGER PRIMARY KEY CHECK(version=2),demo INTEGER NOT NULL CHECK(demo IN(0,1)),revision INTEGER NOT NULL CHECK(revision>=0)); INSERT INTO library VALUES(2,"+(demo?1:0)+",0);"+
            "CREATE TABLE result_kind(name TEXT PRIMARY KEY NOT NULL);"+
            String.Concat(K.Select(k=>"INSERT INTO result_kind VALUES("+Q(k)+");"))+
            String.Concat(Tables.Select(t=>t.Schema()))+
            "CREATE UNIQUE INDEX plot_repeat ON plot(variant,number); COMMIT;");
    }
    class Library {
        public Bundle data;
        public string file;
        int revision;
        public Library(string path) {
            file=path;
            Check(File.Exists(path),"База не найдена.");
            var raw=new List<string[]>();
            Sql(path,"BEGIN; SELECT version,demo,revision FROM library;"+
                String.Concat(Tables.Select(t=>"SELECT "+Q(t.key)+","+String.Join(",",t.cols)+" FROM "+t.key+" ORDER BY rowid;"))+"COMMIT;",raw.Add);
            Check(raw.Count>0 && raw[0][0]=="2","Откройте базу LabNOC Field 2.");
            revision=int.Parse(raw[0][2]);
            data=new Bundle {demo=raw[0][1]=="1"};
            foreach(var a in raw.Skip(1)){
                var table=T(a[0]);
                var row=new Row();
                for(int i=0;i<table.cols.Length;i++) row.Add(table.cols[i],a[i+1]);
                data.rows[table.key].Add(row);
            }
            Validate(data);
        }
        public List<Row> Rows(string table){return data.rows[table];}
        public Row Find(string table,string id){return Rows(table).Single(r=>r["id"]==id);}
        public string Label(string key,Row r){
            if(key=="protocol")return Label("method",Find("method",r["method"]));
            if(key=="instrument_use")return Label("instrument",Find("instrument",r["instrument"]));
            if(key=="instrument")return r["name"]+" · "+r["inventory"]+" · "+Find("organization",r["organization"])["name"];
            if(key=="method")return r["name"]+" · "+Label("indicator",Find("indicator",r["indicator"]));
            if(key=="indicator")return r["name"]+" ("+Find("unit",r["unit"])["name"]+")";
            if(key=="horizon")return Find("soil",r["soil"])["name"]+" · "+r["name"];
            if(key=="researcher")return r["name"]+" · "+Find("organization",r["organization"])["name"];
            if(key=="measurement")return Find("sample",r["sample"])["name"]+" · "+r["kind"];
            return r["name"];
        }
        public string Display(Table t,Row r,string c){
            if(t.key=="instrument_use" && c=="day" && r[c]==""){
                var x=Find("experiment",r["experiment"]);
                return (x["common_day"]!=""?x["common_day"]:x["day"])+" (общая)";
            }
            return r[c]!="" && t.refs.ContainsKey(c)?Label(t.refs[c],Find(t.refs[c],r[c])):r[c];
        }
        static void Validate(Bundle b) {
            Check(b.profile==Profile && b.model=="ODSES 4.1" && b.rows.Count==Tables.Length,"Нужен пакет LabNOC Field 2.");
            var ids=new Dictionary<string,Row>();
            var types=new Row();
            foreach(var t in Tables){
                var seen=new HashSet<string>();
                foreach(var r in b.rows[t.key]){
                    Check(r.Count==t.cols.Length && t.cols.All(c=>r.ContainsKey(c) && r[c]!=null && !r[c].Contains("\0") && r[c]==r[c].Trim() && (r[c]!="" || t.optional.Contains(c))),"Заполните обязательные поля. Раздел «"+t.title+"».");
                    Check(Guid.Parse(r["id"]).ToString()==r["id"] && !ids.ContainsKey(r["id"]),"Повтор идентификатора.");
                    ids.Add(r["id"],r); types.Add(r["id"],t.key);
                    Check(seen.Add(Json.Serialize(t.unique.Select(c=>r[c].ToUpperInvariant()).ToArray())),"Запись уже существует. Проверьте раздел «"+t.title+"».");
                    foreach(var f in t.refs)if(r[f.Key]!=""){
                        Row p;
                        Check(ids.TryGetValue(r[f.Key],out p) && types[r[f.Key]]==f.Value,"Не найдена связь: "+t.labels[f.Key]);
                        if(T(f.Value).Child) Check(p["experiment"]==r["experiment"],"Связь с другим опытом.");
                    }
                    foreach(string c in new[]{"day","common_day"}) if(r.ContainsKey(c) && r[c]!="") Check(DateOk(r[c]),"Укажите дату в формате ГГГГ-ММ-ДД.");
                    if(r.ContainsKey("lat") && (r["lat"]!="" || r["lon"]!="")) Check(Math.Abs(Num(r["lat"]))<=90 && Math.Abs(Num(r["lon"]))<=180,"Проверьте координаты.");
                    if(r.ContainsKey("number")){
                        int n;
                        Check(int.TryParse(r["number"],out n) && n>0 && n.ToString()==r["number"],"Номер повтора — целое число от 1.");
                    }
                    if(t.key=="document") Check(long.Parse(r["bytes"])>=0 && System.Text.RegularExpressions.Regex.IsMatch(r["digest"],"^[a-f0-9]{64}$") && r["name"].IndexOfAny(Path.GetInvalidFileNameChars())<0,"Проверьте имя и SHA-256 документа.");
                    if(t.key=="instrument_use"){
                        var x=ids[r["experiment"]];
                        Check(r["confirmed"]=="да" && (r["day"]!="" || x["common_day"]!="" || x["day"]!=""),"Проверьте принадлежность и дату прибора.");
                    }
                    if(t.key=="measurement"){
                        Check(K.Contains(r["kind"]) && (b.demo || r["kind"]!="демо") && ((r["kind"]=="пропуск")== (r["reading"]=="")),"Значение оставляют пустым только для пропуска. Демо в рабочей базе запрещено.");
                        if(r["kind"]!="текст" && r["reading"]!="") Num(r["reading"]);
                    }
                }
            }
        }
        static string Value(string s){return s==""?"NULL":Q(s);}
        static bool Equal(Row a,Row b){return a.Count==b.Count && a.All(k=>b.ContainsKey(k.Key) && b[k.Key]==k.Value);}
        public bool Used(string key,string id){
            return Tables.Any(t=>t.refs.Any(f=>f.Value==key && Rows(t.key).Any(r=>r[f.Key]==id)));
        }
        // Validate the full candidate before SQLite sees the first write.
        void Commit(Bundle next,string edits,bool seed=false){
            Check(!data.demo || seed,"Демонстрация доступна только для чтения.");
            Validate(next);
            Sql(file,"BEGIN IMMEDIATE; UPDATE library SET revision=CASE WHEN revision="+revision+" THEN revision+1 ELSE -1 END;"+edits+"COMMIT;");
            data=next; revision++;
        }
        Bundle Copy(){return new Bundle {demo=data.demo,rows=data.rows.ToDictionary(x=>x.Key,x=>x.Value.ToList())};}
        static string Insert(Table t,Row r){
            return "INSERT INTO "+t.key+"("+String.Join(",",t.cols)+") VALUES("+String.Join(",",t.cols.Select(c=>Value(r[c])))+");";
        }
        public void Save(string key,Row r){
            var t=T(key);
            var next=Copy();
            int i=Rows(key).FindIndex(a=>a["id"]==r["id"]);
            if(i<0){next.rows[key].Add(r);Commit(next,Insert(t,r));return;}
            var before=Rows(key)[i];
            if(Equal(before,r))return;
            Check(!t.Child || before["experiment"]==r["experiment"],"Изменение опыта запрещено.");
            Check(!t.Child || !Used(key,r["id"]),"Есть зависимые строки. Добавьте отдельную запись, чтобы сохранить связь.");
            Check(!t.Shared || !Used(key,r["id"]),"Запись уже использована. Создайте новую редакцию под другим названием.");
            if(key=="experiment" && (before["day"]!=r["day"] || before["common_day"]!=r["common_day"]))
                Check(!Rows("instrument_use").Any(e=>e["experiment"]==r["id"] && e["day"]==""),"Сначала уточните даты назначенных приборов. Подтверждение относится к прежней дате.");
            next.rows[key][i]=r;
            Commit(next,"UPDATE "+key+" SET "+String.Join(",",t.cols.Skip(1).Select(c=>c+"="+Value(r[c])))+" WHERE id="+Q(r["id"])+";");
        }
        public void Delete(string key,Row r){
            Check(!Used(key,r["id"]),"Запись используется. Сначала проверьте связи.");
            var next=Copy();next.rows[key].Remove(r);
            Commit(next,"DELETE FROM "+key+" WHERE id="+Q(r["id"])+";");
        }
        public Bundle Select(IEnumerable<string> selected,bool results){
            var wanted=new HashSet<string>(selected);
            Check(wanted.Count>0 && wanted.All(id=>Rows("experiment").Any(r=>r["id"]==id)),"Выберите опыт.");
            var b=new Bundle {demo=data.demo};
            foreach(var t in Tables.Reverse()){
                if(!results && (t.key=="measurement" || t.key=="conclusion" || t.key=="document"))continue;
                foreach(var r in Rows(t.key)){
                    if(!(t.Child?wanted.Contains(r["experiment"]):wanted.Contains(r["id"])))continue;
                    b.rows[t.key].Add(new Row(r));
                    foreach(var f in t.refs.Keys)if(r[f]!="")wanted.Add(r[f]);
                }
            }
            Validate(b);return b;
        }
        public Bundle Subset(IEnumerable<string> selected,IEnumerable<string> measurements){
            var b=Select(selected,false);
            var keep=new HashSet<string>(measurements);
            var requested=new HashSet<string>(b.rows["experiment"].Select(r=>r["id"]));
            foreach(var r in Rows("measurement").Where(r=>requested.Contains(r["experiment"]) && keep.Contains(r["id"])))
                b.rows["measurement"].Add(new Row(r));
            Check(b.rows["measurement"].Count==keep.Count && keep.Count>0,"Выберите хотя бы одно измерение.");
            Validate(b);return b;
        }
        public int Merge(Bundle incoming,bool seed=false){
            Check(incoming.demo==data.demo,"Демо нельзя смешивать с исследованиями.");
            Validate(incoming);
            var next=Copy();
            var sql=new StringBuilder();int added=0;
            foreach(var t in Tables)foreach(var row in incoming.rows[t.key]){
                var old=Rows(t.key).FirstOrDefault(r=>r["id"]==row["id"]);
                if(old!=null){
                    Check(Equal(row,old),"Конфликт в разделе «"+t.title+"». Ничего не изменено.");
                    continue;
                }
                next.rows[t.key].Add(row);
                sql.Append(Insert(t,row));added++;
            }
            if(added>0)Commit(next,sql.ToString(),seed);
            return added;
        }
        public string Duplicate(string id,string name){
            var b=Select(new[]{id},false);
            var map=new Row();
            foreach(var t in Tables.Where(t=>!t.Shared))foreach(var r in b.rows[t.key]){
                map[r["id"]]=Id();r["id"]=map[r["id"]];
                foreach(var f in t.refs.Keys)if(map.ContainsKey(r[f])) r[f]=map[r[f]];
            }
            var x=b.rows["experiment"].Single();x["name"]=name.Trim();
            foreach(string k in new[]{"instrument_use","activity","sample"})b.rows[k].Clear();
            Merge(b);return x["id"];
        }
    }
    static string[] R={"Вариант","Проба","Параллель №","Код метода","Вид","Значение","Источник / причина","Дата"};
    static IEnumerable<string[]> Measurements(Library db,string experiment){
        foreach(var m in db.Rows("measurement").Where(a=>a["experiment"]==experiment)){
            var sample=db.Find("sample",m["sample"]);
            var plot=db.Find("plot",sample["plot"]);
            var method=db.Find("method",db.Find("protocol",m["protocol"])["method"]);
            yield return new[]{db.Find("variant",plot["variant"])["name"],sample["name"],m["number"],method["name"],m["kind"],m["reading"],m["origin"],m["day"]};
        }
    }
    static XNamespace ns="http://schemas.openxmlformats.org/spreadsheetml/2006/main";
    const string rel="http://schemas.openxmlformats.org/officeDocument/2006/relationships";
    static void Part(ZipArchive z,string name,string xml) {
        using(var w=new StreamWriter(z.CreateEntry(name).Open())) w.Write(xml);
    }
    static void Workbook(string path,string experiment,bool demo,IEnumerable<string[]> measurements) {
        using(var stream=new FileStream(path,FileMode.CreateNew,FileAccess.Write))
        using(var z=new ZipArchive(stream,ZipArchiveMode.Create)) {
            Part(z,"[Content_Types].xml","<Types xmlns='http://schemas.openxmlformats.org/package/2006/content-types'><Default Extension='rels' ContentType='application/vnd.openxmlformats-package.relationships+xml'/><Override PartName='/xl/workbook.xml' ContentType='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml'/><Override PartName='/xl/worksheets/sheet1.xml' ContentType='application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml'/></Types>");
            string links="<Relationships xmlns='http://schemas.openxmlformats.org/package/2006/relationships'><Relationship Id='rId1' Type='"+rel;
            Part(z,"_rels/.rels",links+"/officeDocument' Target='xl/workbook.xml'/></Relationships>");
            Part(z,"xl/_rels/workbook.xml.rels",links+"/worksheet' Target='worksheets/sheet1.xml'/></Relationships>");
            Part(z,"xl/workbook.xml","<workbook xmlns='"+ns+"' xmlns:r='"+rel+"'><sheets><sheet name='Результаты' sheetId='1' r:id='rId1'/></sheets></workbook>");
            var data=new XElement(ns+"sheetData");
            var rows=new[]{new[]{demo?Demo:"field/2",experiment},R.Take(8).ToArray()}.Concat(measurements);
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
    static void ImportRows(Library db,string experiment,string path) {
        Check(!db.data.demo,"Откройте рабочий опыт.");
        var pack=db.Select(new[]{experiment},true);
        var rows=Measurements(db,experiment).ToList();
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
                if(i==1) Check(r[0]=="field/2" && (r[1]==experiment || r[1]=="template"),"Демонстрационная или чужая книга.");
                else if(i==2) Check(r.Take(8).SequenceEqual(R.Take(8)),"Изменены заголовки.");
                else if(r.Any(x=>x!="")) {
                    var existing=rows.FirstOrDefault(x=>Key(x)==Key(r));
                    if(existing!=null) Check(existing.Take(8).SequenceEqual(r.Take(8)),"Конфликт повтора. Сверьте результат вручную.");
                    else {
                        var sample=pack.rows["sample"].SingleOrDefault(a=>a["name"]==r[1]);
                        var method=pack.rows["protocol"].SingleOrDefault(a=>db.Find("method",a["method"])["name"]==r[3]);
                        Check(sample!=null && method!=null,"Строка "+i+". Проверьте код пробы и назначенную методику.");
                        var plot=db.Find("plot",sample["plot"]);
                        Check(db.Find("variant",plot["variant"])["name"]==r[0],"Вариант пробы не совпал.");
                        pack.rows["measurement"].Add(NewRow("measurement",experiment,sample["id"],method["id"],r[2],r[4],r[5],r[6],r[7]));
                        rows.Add(r);
                    }
                }
            }
            Check(i>=2,"Отсутствует заголовок.");
        }
        db.Merge(pack);
    }
    static Bundle ReadBundle(string json){
        var raw=Json.Deserialize<RowEnvelope>(json);
        Check(raw!=null && raw.profile==Profile && raw.model=="ODSES 4.1" && raw.demo.HasValue && raw.rows!=null && raw.rows.Count==Tables.Length &&
              raw.rows.ContainsKey("experiment") && raw.rows["experiment"].Count>0,"Выберите экспортированные опыты LabNOC Field 2.");
        return new Bundle{demo=raw.demo.Value,rows=raw.rows};
    }
    public class RowEnvelope {
        public string profile {get;set;}
        public string model {get;set;}
        public bool? demo {get;set;}
        public Dictionary<string,List<Row>> rows {get;set;}
    }
    static string Hash(byte[] bytes){
        using(var sha=System.Security.Cryptography.SHA256.Create())return BitConverter.ToString(sha.ComputeHash(bytes)).Replace("-","").ToLowerInvariant();
    }
    static string Manifest(Library db,string id){
        var b=db.Select(new[]{id},false);
        var x=b.rows["experiment"].Single();
        var context=new Dictionary<string,object>{
            {"@version",1.1},{"@vocab","https://raw.githubusercontent.com/romanbabenkorostov-ux/digital_shadow/main/odses/provenance.ttl#"},
            {"id","@id"},{"type","@type"},{"series",new Row{{"@type","@id"}}},{"previous",new Row{{"@type","@id"}}},{"file",new Row{{"@type","@id"}}},
            {"prov","http://www.w3.org/ns/prov#"},{"dct","http://purl.org/dc/terms/"},{"dcat","http://www.w3.org/ns/dcat#"}};
        var docs=db.Rows("document").Where(r=>r["experiment"]==id).ToArray();
        b.rows["document"].AddRange(docs);
        var output=new Dictionary<string,object>{
            {"@context",context},{"id","urn:sha256:"+Hash(Encoding.UTF8.GetBytes(Json.Serialize(b)))},
            {"type","prov:Plan"},{"dct:subject",id},{"dct:description",(b.demo?Demo+" · ":"")+x["name"]},
            {"sources",docs.Select(d=>new Dictionary<string,object>{{"type",new[]{"SourceFile","dcat:Distribution"}},{"filename",d["name"]},{"sha256",d["digest"]},{"dcat:byteSize",long.Parse(d["bytes"])},{"dct:description",d["description"]}}).ToArray()}};
        return Json.Serialize(output);
    }
    static string Report(Library db,string id){
        var b=db.Select(new[]{id},true);
        var html=new StringBuilder("<!doctype html><meta charset=utf-8><title>LabNOC Field</title><style>body{font:17px Segoe UI;margin:5%;color:#184d40}th,td{padding:9px;border-bottom:1px solid #ccc;text-align:left}table{border-collapse:collapse}</style>");
        html.Append("<h1>"+(b.demo?Demo+" · ":"")+H(db.Find("experiment",id)["name"])+"</h1>");
        foreach(var t in Tables.Where(t=>b.rows[t.key].Count>0)){
            var cols=t.cols.Where(c=>c!="id" && c!="experiment").ToArray();
            html.Append("<h2>"+t.title+"</h2><table><tr>"+String.Concat(cols.Select(c=>"<th>"+t.labels[c]+"</th>"))+"</tr>");
            foreach(var r in b.rows[t.key])html.Append("<tr>"+String.Concat(cols.Select(c=>"<td>"+H(db.Display(t,r,c))+"</td>"))+"</tr>");
            html.Append("</table>");
        }
        return html.ToString();
    }
    Library db;
    string current="", section="";
    static string Recent=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"LabNOCField","last.txt");
    static readonly Color Green=Color.FromArgb(21,80,68);
    Panel content=new Panel{Dock=DockStyle.Fill,Padding=new Padding(20,12,20,12)};
    FlowLayoutPanel nav=new FlowLayoutPanel{Dock=DockStyle.Top,AutoSize=true,Padding=new Padding(10,6,0,6),BackColor=Green};
    Label heading=new Label{Dock=DockStyle.Top,AutoSize=false,Height=57,Font=new Font("Segoe UI",15,FontStyle.Bold),ForeColor=Green,TextAlign=ContentAlignment.MiddleLeft};
    static void Safe(Action a){
        try{a();}catch(Exception e){MessageBox.Show(e.Message,Product,MessageBoxButtons.OK,MessageBoxIcon.Information);}
    }
    static Button Btn(string name,Action a,bool primary=false){
        var b=new Button{Text=name,AutoSize=true,AutoSizeMode=AutoSizeMode.GrowAndShrink,FlatStyle=FlatStyle.Flat,
            BackColor=primary?Green:Color.White,ForeColor=primary?Color.White:Green,Padding=new Padding(10,6,10,6),Cursor=Cursors.Hand};
        b.FlatAppearance.BorderColor=Color.FromArgb(180,205,192);
        b.Click+=(s,e)=>Safe(a);
        return b;
    }
    FieldLab(){
        Text=Product; Font=new Font("Segoe UI",10.5f);Width=1180; Height=760; MinimumSize=new Size(780,550);
        StartPosition=FormStartPosition.CenterScreen;BackColor=Color.FromArgb(244,248,245);
        Controls.Add(content);Controls.Add(nav);Start();
    }
    static void Clear(Control c){while(c.Controls.Count>0)c.Controls[0].Dispose();}
    void Page(string title){
        foreach(var c in content.Controls.Cast<Control>().Where(c=>c!=heading).ToList())c.Dispose();
        if(heading.Parent==null)content.Controls.Add(heading);
        heading.Text=title;
    }
    void Body(Control c){
        c.Dock=DockStyle.Fill;content.Controls.Add(c);c.BringToFront();
    }
    void Start(){
        db=null;current="";Text=Product;Clear(nav);
        Page("LabNOC Field    /    С чего начнём?");
        var start=new FlowLayoutPanel{FlowDirection=FlowDirection.TopDown,AutoScroll=true,Padding=new Padding(8,12,8,12),WrapContents=false};
        start.Controls.Add(Btn("Создать базу исследований",()=>SaveAs("sqlite","Исследования",p=>{Create(p);Open(p);}),true));
        start.Controls.Add(Btn("Открыть базу исследований",()=>Pick("База исследований|*.sqlite",Open)));
        start.Controls.Add(Btn("Продолжить работу",()=>{
            Check(File.Exists(Recent),"Сначала откройте свою базу.");
            var last=File.ReadAllLines(Recent);Open(last[0]);
            if(last.Length>=3 && db.Rows("experiment").Any(r=>r["id"]==last[1]) && Steps.Contains(last[2])) ShowTable(last[2],last[1]);
        }));
        start.Controls.Add(Btn("Посмотреть демонстрационный пример",()=>Open(Path.Combine(Home,"demo.sqlite"))));
        start.Controls.Add(Btn("Изучить инструкцию",HelpPage));
        start.Controls.Add(new Label{AutoSize=true,MaximumSize=new Size(680,0),Margin=new Padding(4,22,4,0),Text="Одна база объединяет проекты и опыты. Введённые записи сохраняются сразу после подтверждения. Для каждой организации можно завести отдельную базу."});
        Body(start);
    }
    static void HelpPage(){System.Diagnostics.Process.Start(Path.Combine(Home,"start.html"));}
    static void Pick(string filter,Action<string> action){
        using(var d=new OpenFileDialog{Filter=filter}) if(d.ShowDialog()==DialogResult.OK) action(d.FileName);
    }
    static void SaveAs(string ext,string title,Action<string> action){
        using(var d=new SaveFileDialog{Filter=ext+"|*."+ext,FileName=title+"."+ext,AddExtension=true}){
            if(d.ShowDialog()!=DialogResult.OK)return;
            Check(!File.Exists(d.FileName) && Path.GetExtension(d.FileName).ToLowerInvariant()=="."+ext,"Укажите новое имя файла с расширением ."+ext);
            action(d.FileName);
        }
    }
    void Remember(){
        if(db.data.demo || testing)return;
        Directory.CreateDirectory(Path.GetDirectoryName(Recent));
        File.WriteAllLines(Recent,new[]{db.file,current,section});
    }
    void Open(string path){
        if(String.Equals(Path.GetFullPath(path),Path.Combine(Home,"empty.sqlite"),StringComparison.OrdinalIgnoreCase)){
            SaveAs("sqlite","Исследования",p=>{Create(p);Open(p);});return;
        }
        db=new Library(path);current="";
        Text=Product+"    /    "+Path.GetFileName(path)+(db.data.demo?"    /    "+Demo:"");
        Clear(nav);
        nav.Controls.Add(Btn("Начало",Start));
        nav.Controls.Add(Btn("Мои опыты",()=>ShowTable("experiment","")));
        if(!db.data.demo)nav.Controls.Add(Btn("Создать опыт",NewExperiment));
        nav.Controls.Add(Btn("Справочники",()=>ShowTable("project","")));
        if(!db.data.demo)nav.Controls.Add(Btn("Импортировать",()=>Pick("Пакет опытов|*.json",p=>{
            Check(new FileInfo(p).Length<16000000,"Слишком большой пакет. Разделите опыты.");
            int n=db.Merge(ReadBundle(File.ReadAllText(p)));
            ShowTable("experiment","");MessageBox.Show("Добавлено записей: "+n);
        })));
        nav.Controls.Add(Btn("Экспортировать",Export));
        nav.Controls.Add(Btn("Отчёты",()=>{RequireCurrent(); SaveAs("html","Отчёт",p=>File.WriteAllText(p,Report(db,current)));}));
        if(!db.data.demo)nav.Controls.Add(Btn("Резервная копия",()=>SaveAs("sqlite","Копия",p=>Sql(db.file,"VACUUM INTO "+Q(p)+";"))));
        nav.Controls.Add(Btn("Помощь",HelpPage));
        ShowTable("experiment","");
    }
    void RequireCurrent(){Check(current!="","Откройте нужный опыт двойным щелчком в «Мои опыты».");}
    void NewExperiment(){
        string id=Edit("experiment",null);
        if(id!=null) ShowTable("variant",id);
    }
    class Choice{
        public string id,text;
        public override string ToString(){return text;}
    }
    void Options(ComboBox box,string key,string selected,bool optional){
        box.Items.Clear();
        if(optional)box.Items.Add(new Choice{id="",text="Пока не указано"});
        foreach(var r in db.Rows(key).Where(r=>!T(key).Child || r["experiment"]==current).OrderBy(r=>db.Label(key,r)))
            box.Items.Add(new Choice{id=r["id"],text=db.Label(key,r)});
        box.SelectedItem=box.Items.Cast<Choice>().FirstOrDefault(c=>c.id==selected);
    }
    string Edit(string key,Row old,bool asCopy=false){
        Check(!db.data.demo,"Демо доступно только для чтения.");
        var t=T(key);
        var r=old==null?NewRow(key):new Row(old);
        if(t.Child)r["experiment"]=current;
        if(asCopy) r["id"]=Id();
        if(old==null && r.ContainsKey("day") && (!t.optional.Contains("day") || key=="experiment"))r["day"]=Today();
        if(key=="instrument_use")r["confirmed"]="";
        if(old==null && r.ContainsKey("number"))r["number"]="1";
        if(key=="document" && old==null){
            Pick("Файл|*.*",p=>{
                r["name"]=Path.GetFileName(p);r["bytes"]=new FileInfo(p).Length.ToString();
                using(var sha=System.Security.Cryptography.SHA256.Create())
                using(var stream=File.OpenRead(p))r["digest"]=BitConverter.ToString(sha.ComputeHash(stream)).Replace("-","").ToLowerInvariant();
            });
            if(r["name"]=="")return null;
        }
        using(var dlg=new Form{Text=t.title+"   ·   "+Product,Width=740,Height=660,StartPosition=FormStartPosition.CenterParent,Font=Font,MinimumSize=new Size(620,430)}){
            var form=new TableLayoutPanel{Dock=DockStyle.Fill,ColumnCount=3,AutoScroll=true,Padding=new Padding(12)};
            form.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute,215));
            form.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,100));
            form.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute,84));
            var get=new Dictionary<string,Func<string>>();
            foreach(string c in t.cols.Skip(1).Where(c=>c!="experiment" && (!asCopy || key!="experiment" || c=="name"))){
                string label=t.labels[c]+(t.optional.Contains(c)?"":" *");
                form.Controls.Add(new Label{Text=label,AutoSize=true,MaximumSize=new Size(206,0),Margin=new Padding(3,10,0,6)});
                Control add=new Label{Width=1};
                if(t.refs.ContainsKey(c)){
                    string target=t.refs[c];
                    var box=new ComboBox{Dock=DockStyle.Top,DropDownStyle=ComboBoxStyle.DropDownList,AccessibleName=label,DropDownWidth=450};
                    Options(box,target,r[c],t.optional.Contains(c));
                    form.Controls.Add(box);
                    add=Btn("+",()=>{string id=Edit(target,null);if(id!=null)Options(box,target,id,t.optional.Contains(c));});
                    add.AccessibleName="Добавить: "+t.labels[c];
                    get[c]=()=>box.SelectedItem==null?"":((Choice)box.SelectedItem).id;
                }else if(c=="kind" || c=="confirmed"){
                    var box=new ComboBox{Dock=DockStyle.Top,DropDownStyle=ComboBoxStyle.DropDownList,AccessibleName=label};
                    box.Items.AddRange(c=="kind"?K.Take(4).ToArray():new[]{"да"});
                    box.SelectedItem=r[c];form.Controls.Add(box);get[c]=()=>box.Text;
                }else{
                    bool multi=new[]{"basis","conditions","description","question"}.Contains(c);
                    var box=new TextBox{Dock=DockStyle.Top,Text=r[c],AccessibleName=label,Multiline=multi,Height=multi?65:30,
                        ReadOnly=key=="document" && c!="description"};
                    form.Controls.Add(box);get[c]=()=>box.Text.Trim();
                }
                form.Controls.Add(add);
            }
            var bottom=new FlowLayoutPanel{Dock=DockStyle.Bottom,Height=58};
            bottom.Controls.Add(Btn(asCopy?"Создать копию":"Сохранить",()=>{
                foreach(var f in get)r[f.Key]=f.Value();
                if(asCopy && key=="experiment"){
                    string id=db.Duplicate(old["id"],r["name"]);r["id"]=id;
                }else db.Save(key,r);
                dlg.DialogResult=DialogResult.OK;
            },true));
            bottom.Controls.Add(Btn("Отмена",()=>dlg.Close()));
            dlg.Controls.Add(form);dlg.Controls.Add(bottom);
            string hint="* Обязательные поля. Даты в формате ГГГГ-ММ-ДД. Кнопка + создаёт новую запись.";
            if(key=="instrument_use"){
                var x=db.Find("experiment",current);
                hint="Дата набора: "+(x["common_day"]!=""?x["common_day"]:x["day"])+". При необходимости укажите другую дату. Подтвердите владельца на эту дату.";
            }
            dlg.Controls.Add(new Label{Text=hint,Height=55,Dock=DockStyle.Top,Padding=new Padding(12,5,0,0),ForeColor=Green});
            return dlg.ShowDialog(this)==DialogResult.OK?r["id"]:null;
        }
    }
    void ShowTable(string key,string id){
        current=id;section=key;Remember();
        var t=T(key);
        bool list=key=="experiment" && id=="";
        string prefix=db.data.demo?"ДЕМО · ":"";
        Page(prefix+(list?"Мои опыты":t.Shared?"Общие справочники":db.Find("experiment",id)["name"]+"   /   "+t.title));
        var wrap=new Panel();Body(wrap);
        var tools=new FlowLayoutPanel{Dock=DockStyle.Top,AutoSize=true};
        var table=new DataGridView{Dock=DockStyle.Fill,ReadOnly=true,AllowUserToAddRows=false,AllowUserToDeleteRows=false,RowHeadersVisible=false,
            BackgroundColor=Color.White,BorderStyle=BorderStyle.None,AutoSizeColumnsMode=DataGridViewAutoSizeColumnsMode.DisplayedCells,
            SelectionMode=DataGridViewSelectionMode.FullRowSelect,MultiSelect=false,ColumnHeadersHeightSizeMode=DataGridViewColumnHeadersHeightSizeMode.AutoSize};
        table.RowTemplate.Height=36;
        table.DefaultCellStyle.SelectionBackColor=Green;
        var cols=list?new[]{"name","project","site","day","question"}:t.cols.Where(c=>c!="id" && c!="experiment").ToArray();
        foreach(var c in cols)table.Columns.Add(c,t.labels[c]);
        var search=new TextBox{Width=200,AccessibleName="Поиск по всем столбцам",Margin=new Padding(8,9,8,4)};
        Action refresh=()=>{
            table.Rows.Clear();
            foreach(var r in db.Rows(key)){
                if(t.Child && r["experiment"]!=id || key=="experiment" && !list && r["id"]!=id) continue;
                var values=cols.Select(c=>db.Display(t,r,c)).ToArray();
                if(!t.cols.Skip(1).Any(c=>db.Display(t,r,c).IndexOf(search.Text.Trim(),StringComparison.CurrentCultureIgnoreCase)>=0))continue;
                table.Rows[table.Rows.Add(values.Cast<object>().ToArray())].Tag=r;
            }
        };
        search.TextChanged+=(s,e)=>refresh();
        Func<Row> selected=()=>{Check(table.CurrentRow!=null,"Выберите строку.");return (Row)table.CurrentRow.Tag;};
        Action edit=()=>{
            var r=selected();
            bool version=t.Shared && db.Used(key,r["id"]);
            if(version && MessageBox.Show("Запись уже используется. Создать редакцию с новым обозначением и сохранить прежние назначения?",Product,MessageBoxButtons.YesNo)!=DialogResult.Yes)return;
            if(Edit(key,r,version)!=null)ShowTable(key,id);
        };
        Action open=()=>ShowTable("experiment",selected()["id"]);
        table.CellDoubleClick+=(s,e)=>{if(e.RowIndex>=0){if(list)Safe(open);else if(!db.data.demo)Safe(edit);}};
        tools.Controls.Add(new Label{Text="Поиск",AutoSize=true,Margin=new Padding(0,12,0,0)});
        tools.Controls.Add(search);
        if(list)tools.Controls.Add(Btn("Открыть опыт",open,true));
        if(!db.data.demo){
            if(key!="experiment")tools.Controls.Add(Btn("Добавить",()=>{if(Edit(key,null)!=null){search.Clear();refresh();}},true));
            tools.Controls.Add(Btn("Изменить",edit));
            if(list)tools.Controls.Add(Btn("На основе…",()=>{var copy=Edit(key,selected(),true);if(copy!=null) ShowTable("variant",copy);}));
            if(key!="experiment")tools.Controls.Add(Btn("Удалить",()=>{
                var r=selected();
                if(MessageBox.Show("Удалить выбранную запись?",Product,MessageBoxButtons.YesNo)==DialogResult.Yes){db.Delete(key,r);refresh();}
            }));
        }
        if(key=="measurement"){
            tools.Controls.Add(Btn("Выдать XLSX",()=>SaveAs("xlsx","Замеры",p=>Workbook(p,id,db.data.demo,Measurements(db,id)))));
            if(!db.data.demo)tools.Controls.Add(Btn("Принять XLSX",()=>Pick("Книга|*.xlsx",p=>{ImportRows(db,id,p);refresh();})));
        }
        if(key=="document")tools.Controls.Add(Btn("Список файлов",()=>SaveAs("jsonld","Источники",p=>File.WriteAllText(p,Manifest(db,id)))));
        wrap.Controls.Add(table);wrap.Controls.Add(tools);
        if(!list){
            var menu=new FlowLayoutPanel{Dock=DockStyle.Left,Width=198,AutoScroll=true,FlowDirection=FlowDirection.TopDown,WrapContents=false};
            int num=0;
            foreach(var a in Tables.Where(a=>a.Shared==t.Shared)){
                var button=Btn((++num)+"   "+a.title,()=>ShowTable(a.key,id),a.key==key);menu.Controls.Add(button);
            }
            wrap.Controls.Add(menu);
        }
        var hint=new Label{Dock=DockStyle.Top,Height=54,ForeColor=Green,Text=list?(db.data.demo?"Откройте учебный опыт двойным щелчком. Чтобы начать своё исследование, выберите «Начало».":"Откройте опыт или выберите «Создать опыт». Поиск учитывает название, проект, даты и участок."):t.Shared?"Эти записи доступны всем опытам базы. В использованной записи сохраняется прежняя формулировка.":t.question};
        wrap.Controls.Add(hint);
        if(!list && !t.Shared) {
            var next=new FlowLayoutPanel{Dock=DockStyle.Bottom,Height=58};
            int pos=Array.IndexOf(Steps,key);
            if(pos>0)next.Controls.Add(Btn("← Назад",()=>ShowTable(Steps[pos-1],id)));
            if(pos<Steps.Length-1)next.Controls.Add(Btn("Далее → "+T(Steps[pos+1]).title,()=>ShowTable(Steps[pos+1],id),true));
            if(key=="protocol")next.Controls.Add(Btn("Без приборов → Пробы",()=>ShowTable("sample",id)));
            if(key=="sample")next.Controls.Add(Btn("Без документов → Результаты",()=>ShowTable("measurement",id)));
            next.Controls.Add(Btn("Вернуться к списку",()=>ShowTable("experiment","")));
            wrap.Controls.Add(next);
        }
        refresh();
    }
    void Export(){
        using(var d=new Form{Text="Какие опыты передать?",Width=640,Height=500,Font=Font,StartPosition=FormStartPosition.CenterParent}){
            var list=new CheckedListBox{Dock=DockStyle.Fill,CheckOnClick=true};
            foreach(var x in db.Rows("experiment"))list.Items.Add(new Choice{id=x["id"],text=db.Find("project",x["project"])["name"]+" · "+x["name"]},current==x["id"]);
            var footer=new FlowLayoutPanel{Dock=DockStyle.Bottom,Height=155,FlowDirection=FlowDirection.TopDown};
            var full=new CheckBox{Text="Включить результаты, выводы и описания документов",AutoSize=true};
            footer.Controls.Add(full);
            footer.Controls.Add(Btn("Выбрать отдельные замеры…",()=>{
                string[] chosen=list.CheckedItems.Cast<Choice>().Select(x=>x.id).ToArray();
                var allowed=db.Select(chosen,true);
                using(var dialog=new Form{Text="Только отмеченные замеры, без выводов и документов",Width=780,Height=500,StartPosition=FormStartPosition.CenterParent}){
                    var checks=new CheckedListBox{Dock=DockStyle.Fill,CheckOnClick=true};
                    foreach(var m in allowed.rows["measurement"]) checks.Items.Add(new Choice{id=m["id"],text=db.Find("experiment",m["experiment"])["name"]+" · "+db.Label("measurement",m)+" · "+db.Label("protocol",db.Find("protocol",m["protocol"]))+" · № "+m["number"]+" · "+m["day"]+" · "+m["reading"]});
                    var save=Btn("Передать выбранные замеры",()=>{
                        var pack=db.Subset(chosen,checks.CheckedItems.Cast<Choice>().Select(x=>x.id));
                        SaveAs("json",db.data.demo?"DEMO":"Замеры",p=>{File.WriteAllText(p,Json.Serialize(pack));dialog.DialogResult=DialogResult.OK;});
                    });
                    save.Dock=DockStyle.Bottom;dialog.Controls.Add(checks);dialog.Controls.Add(save);
                    if(dialog.ShowDialog(d)==DialogResult.OK)d.DialogResult=DialogResult.OK;
                }
            }));
            footer.Controls.Add(Btn("Сохранить выбранные опыты",()=>{
                var b=db.Select(list.CheckedItems.Cast<Choice>().Select(x=>x.id),full.Checked);
                SaveAs("json",db.data.demo?"DEMO":"Опыты",p=>{File.WriteAllText(p,Json.Serialize(b));d.DialogResult=DialogResult.OK;});
            },true));
            d.Controls.Add(list);d.Controls.Add(footer);d.ShowDialog(this);
        }
    }
    static bool testing;
    static Bundle Example(bool demo){
        var b=new Bundle{demo=demo};
        Func<string,Row,string> add=(k,r)=>{b.rows[k].Add(r);return r["id"];};
        string org=add("organization",NewRow("organization","Учебный центр А"));
        string other=add("organization",NewRow("organization","Учебный центр Б"));
        string author=add("researcher",NewRow("researcher","Учебный наблюдатель",org));
        string inst=add("instrument",NewRow("instrument","Датчик А","ДЕМО-1",org));
        string inst2=add("instrument",NewRow("instrument","Датчик Б","ДЕМО-2",other));
        string unit=add("unit",NewRow("unit","%"));
        string indicator=add("indicator",NewRow("indicator","Влажность",unit));
        string method=add("method",NewRow("method","М1","Записать показание",indicator));
        string project=add("project",NewRow("project","Учебное исследование"));
        string project2=add("project",NewRow("project","Проверка сезона"));
        string soil=add("soil",NewRow("soil","Условная почва"));
        string horizon=add("horizon",NewRow("horizon","0–10 см",soil));
        string crop=add("crop",NewRow("crop","Учебная культура"));
        string day="2026-06-01";
        for(int i=1;i<=3;i++){
            string site=add("site",NewRow("site","Тестовая площадка "+i,"10","20"));
            string id=add("experiment",NewRow("experiment","Учебный опыт "+i,i==3?project2:project,"Влияет ли полив?",site,horizon,crop,author,day,day,"Синтетический пример"));
            var variant=add("variant",NewRow("variant",id,"Контроль","Без изменения"));
            var plot=add("plot",NewRow("plot",id,"Участок А",variant,"1"));
            add("activity",NewRow("activity",id,"Осмотр",day,plot));
            var protocol=add("protocol",NewRow("protocol",id,method));
            add("instrument_use",NewRow("instrument_use",id,inst,org,"","да"));
            if(i==1)add("instrument_use",NewRow("instrument_use",id,inst2,other,"2026-06-02","да"));
            var sample=add("sample",NewRow("sample",id,"П1",plot,day,"Почва"));
            add("measurement",NewRow("measurement",id,sample,protocol,"1",demo?"демо":"измерено",i==1?"0":"12","Учебный журнал "+i,day));
            add("measurement",NewRow("measurement",id,sample,protocol,"2","пропуск","","Нет показания",day));
            add("conclusion",NewRow("conclusion",id,"Недостаточно данных",author,"Учебное обоснование",day));
            add("document",NewRow("document",id,"example.txt",Hash(new byte[0]),"0","Пустой учебный файл"));
        }
        return b;
    }
    static void Seed(string folder){
        Create(Path.Combine(folder,"empty.sqlite"));
        Create(Path.Combine(folder,"demo.sqlite"),true);
        var db=new Library(Path.Combine(folder,"demo.sqlite"));
        db.Merge(Example(true),true);
        string id=db.Rows("experiment")[0]["id"];
        Workbook(Path.Combine(folder,"template.xlsx"),"template",false,new string[0][]);
        Workbook(Path.Combine(folder,"example-demo.xlsx"),id,true,Measurements(db,id));
        File.WriteAllText(Path.Combine(folder,"example-demo.html"),Report(db,id));
    }
    static void Verify(string folder,bool reopen){
        testing=true;
        Directory.CreateDirectory(folder);
        string dbfile=Path.Combine(folder,"research.sqlite");
        using(var app=new FieldLab()){
            app.Show();Application.DoEvents();
            if(!reopen){
                Create(dbfile);app.Open(dbfile);
                Check(app.db.Rows("experiment").Count==0,"empty");
                app.db.Merge(Example(false));
                app.ShowTable("instrument_use",app.db.Rows("experiment")[0]["id"]);
                Application.DoEvents();
                return;
            }
            app.Open(dbfile);
            var db=app.db;
            var stale=new Library(dbfile);
            var project=new Row(db.Rows("project")[0]);
            project["name"]="Изменение";
            try{db.Save("project",project);throw new Exception("in use");}catch(InvalidDataException){}
            var passport=new Row(db.Rows("experiment")[0]);
            passport["conditions"]="Учебный пример";
            db.Save("experiment",passport);
            try{stale.Save("project",NewRow("project","Конфликт"));throw new Exception("stale");}catch(IOException){}
            Check(new Library(dbfile).Rows("project").Count==2,"rollback");
            var ids=db.Rows("experiment").Select(x=>x["id"]).ToArray();
            Check(ids.Length==3 && db.Rows("organization").Count==2 && db.Rows("instrument").Count==2,"catalog");
            Check(db.Rows("protocol").Select(x=>x["method"]).Distinct().Count()==1 && db.Rows("protocol").Count==3,"method");
            Check(db.Rows("instrument_use").GroupBy(x=>x["instrument"]).Max(g=>g.Count())==3,"instrument");
            Check(db.Rows("instrument_use").Where(r=>r["experiment"]==ids[0]).Select(r=>r["organization"]).Distinct().Count()==2,"owners");
            foreach(string k in Steps){app.ShowTable(k,ids[0]);Application.DoEvents();}
            foreach(var t in Tables.Where(t=>t.Shared))app.ShowTable(t.key,"");
            var one=db.Select(ids.Take(1),true);
            var subset=db.Subset(ids.Take(1),new[]{one.rows["measurement"][0]["id"]});
            Check(subset.rows["measurement"].Count==1 && subset.rows["conclusion"].Count==0,"selection");
            string json=Json.Serialize(one);
            File.WriteAllText(Path.Combine(folder,"one.json"),json);
            File.WriteAllText(Path.Combine(folder,"design.jsonld"),Manifest(db,ids[0]));
            File.WriteAllText(Path.Combine(folder,"without.json"),Json.Serialize(db.Select(ids.Take(1),false)));
            File.WriteAllText(Path.Combine(folder,"two.json"),Json.Serialize(db.Select(ids.Take(2),true)));
            string target=Path.Combine(folder,"import.sqlite");
            Create(target);
            var other=new Library(target);
            var incoming=ReadBundle(json);
            Check(other.Merge(incoming)>0 && other.Merge(incoming)==0,"repeat");
            other=new Library(target);
            Check(Json.Serialize(other.Select(ids.Take(1),true))==json,"round trip");
            var changed=Json.Deserialize<Bundle>(json);
            changed.rows["measurement"][0]["reading"]="999";
            try{other.Merge(changed);throw new Exception("overwrite");}catch(InvalidDataException){}
            try{other.Delete("method",other.Rows("method")[0]);throw new Exception("delete");}catch(InvalidDataException){}
            Check(other.Rows("measurement")[0]["reading"]=="0","zero");
            string book=Path.Combine(folder,"work.xlsx");
            Workbook(book,ids[0],false,Measurements(db,ids[0]));
            ImportRows(other,ids[0],book);
            Check(other.Rows("measurement").Count==2,"xlsx");
            Sql(target,"VACUUM INTO "+Q(Path.Combine(folder,"backup.sqlite"))+";");
            string copy=other.Duplicate(ids[0],"Копия");
            Check(other.Select(new[]{copy},true).rows["measurement"].Count==0,"copy");
            try{other.Merge(Example(true));throw new Exception("demo");}catch(InvalidDataException){}
            app.Open(Path.Combine(Home,"demo.sqlite"));
            Check(app.db.data.demo && app.db.Rows("experiment").Count==3,"demo");
        }
    }
    [STAThread] static int Main(string[] args){
        try {
            Application.EnableVisualStyles();
            if(args.Length==2 && args[0]=="--seed") Seed(args[1]);
            else if(args.Length==2 && args[0]=="--verify") Verify(args[1],false);
            else if(args.Length==2 && args[0]=="--reopen") Verify(args[1],true);
            else Application.Run(new FieldLab());
            return 0;
        }catch(Exception e){
            if(args.Length==2)Console.Error.WriteLine(e);
            else MessageBox.Show(e.Message,Product);
            return 1;
        }
    }
}
