"""Small invented case archive matching source CSV/XLSX headers, never real names."""
import csv
import io
import sys
import zipfile
from pathlib import Path
from openpyxl import Workbook

P="Пионерский лагерь"
def make_archive(destination):
    def csv_file(z,name,headers,rows):
        s=io.StringIO()
        writer=csv.writer(s,delimiter=";",lineterminator="\n")
        writer.writerow(headers);writer.writerows(rows)
        z.writestr(name,s.getvalue().encode("utf-8-sig"))
    def xlsx(z,on,arrival,departure):
        w=Workbook()
        w.remove(w.active)
        for name,row in (("Заезд",arrival),("Выезд",departure)):
            sh=w.create_sheet(name)
            sh.append(["Вахта "+on])
            sh.append(["HR"]);sh.append([])
            sh.append(["№","Таб. №","ФИО","Пол","Подразделение","Должность","Смена","Лагерь","Дата заезда","Дата выезда","Примечание"])
            sh.append(row)
        b=io.BytesIO();w.save(b);w.close();z.writestr("Вахта_"+on+".xlsx",b.getvalue())
    with zipfile.ZipFile(destination,"w",compression=zipfile.ZIP_DEFLATED) as z:
        csv_file(z,"сотрудники.csv",["Таб. №","ФИО","Пол","Подразделение","Должность","Категория","Лагерь","Смена","Вахтовая группа","Сменщик (таб. №)"],[
            ["T1","Synthetic One","М","Test","Worker","рабочий",P,"Дневная","1A","T2"],
            ["T2","Synthetic Two","М","Test","Worker","рабочий",P,"Дневная","1B","T1"]])
        csv_file(z,"комнаты.csv",["Комната","Корпус","Лагерь","Этаж","Мест","Женский этаж","Статус"],[
            ["П2-101","П2",P,1,1,"нет","работает"],["П4-101","П4",P,1,1,"нет","работает"]])
        csv_file(z,"койко_места.csv",["Койко-место","Комната","Корпус","Лагерь","Закреплено за (таб. №)","Сменщик (таб. №)"],[
            ["B1","П2-101","П2",P,"T1","T2"],["G1","П4-101","П4",P,"",""]])
        csv_file(z,"гости_брони.csv",["ID","ФИО","Пол","Организация","Цель","Дата заезда","Дата выезда"],[
            ["GUEST1","Synthetic Guest","М","Test","Visit","11.12.2026","13.12.2026"]])
        csv_file(z,"заселение_на_10.12.2026.csv",["Койко-место","Комната","Корпус","Лагерь","Кто","Таб. № / ID","ФИО","Заехал","Плановый выезд"],[
            ["B1","П2-101","П2",P,"Сотрудник","T1","Synthetic One","27.11.2026","12.12.2026"]])
        csv_file(z,"спорт_объекты.csv",["Объект","Лагерь","Мест на одно занятие","Инструктор"],[["Фитнес-зал",P,1,"Synthetic Instructor"]])
        csv_file(z,"спорт_расписание.csv",["День","Начало","Конец","Объект","Лагерь","Тип"],[["Чт","21:00","22:00","Фитнес-зал",P,"Свободное"]])
        xlsx(z,"2026-12-12",[1,"T2","Synthetic Two","М","Test","Worker","Дневная",P,"12.12.2026","27.12.2026",""],[1,"T1","Synthetic One","М","Test","Worker","Дневная",P,"27.11.2026","12.12.2026",""])
        xlsx(z,"2026-12-27",[1,"T1","Synthetic One","М","Test","Worker","Дневная",P,"27.12.2026","11.01.2027",""],[1,"T2","Synthetic Two","М","Test","Worker","Дневная",P,"12.12.2026","27.12.2026",""])

if __name__=="__main__":
    make_archive(Path(sys.argv[1]))
