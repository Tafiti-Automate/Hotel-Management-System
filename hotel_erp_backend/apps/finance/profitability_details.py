"""First two departmental schedules transcribed from client Format sheet.
Source row labels are intentionally retained; total formula policy needs Finance sign-off.
"""
from decimal import Decimal
ZERO=Decimal("0.00")

def section(start,labels):
    return [(start+i,label,"value") for i,label in enumerate(labels.split("|")) if label]

ROOM_ROWS=(
    [(59,"ROOMS DEPARTMENT","heading")]
    +section(61,"ROOM REVENUE|REV. FROM CONFER|CANCELLATION CHARGES|SUNDRY REVENUE|DRIVER ACCOMODATION||UWA BED NIGHT REV|UWA BED NIGHT REV-TAXABLE|AIR BALOON ACCOMODATION|AIR BALOON COMMISSION|NATUREWALK|STAFF TIP|PARTNER ACCO REVENUE|REVENUE-ADMIN FEES")
    +[(75,"TOTAL ROOM REVENUE","total")]
    +section(77,"CASUAL LABOUR|SALARIES & WAGES")+[(80,"TOTAL SALARIES & WAGES","total")]
    +section(82,"EMPL BENEFITS- NSSF CO CONTR|EMPLOYEE MEALS|LEAVE TRANSPORT/VACATION|BAGAGGE ALLOWANCE|OVER TIME|OUT OF STATION ALLOWANCE|TRANSFER ALLOWANCE|STAFF INCENTIVES|REPATRIATION ALLOWANCE|GRATUITY|UNIFORM|RELOCATION/ TRAVEL|HOUSE ALLOWANCE & RENT")
    +[(96,"TOTAL BENEFITS","total"),(97,"TOTAL EMPLOYEE COST","total"),(99,"OPERATING EXPENSES","heading")]
    +section(100,"GLASS|CHINA|SILVER|LINEN|UNIFORM-LAUNDRY|LAUNDRY CHARGES|CLEANING SUPPLIES|CONFEENCE SUPPLIES|DECORATION|MUSIC & ENTERTAINMENT|GUEST SUPPLIES|PRINTING AND STATIONERY|TELEPHONE EXPENSES|INTERNET/EMAIL SERVICES|TRANSPORTATION CHARGES|VEHICLE OPERATIONS -FUEL EXP|TRAVEL & ENTERTAINMENT|FIRE WOOD|HIRE CHARGES|NATUE WALK EXPENSES|OVER BOOKING- ACCOMMODATION|UWA BED NIGHT REV|STAFF TIP EXPENSES")
    +[(124,"TOTAL OPERATING EXP","total"),(125,"DEPT PROFIT/LOSS","total")]
)
FB_ROWS=(
    [(127,"FOOD & BEVERAGE CONSOLIDATED","heading")]
    +section(129,"FOOD|DRIVER FOOD REVENUE|BALOON SAFARI FOOD|BEVERAGE|TOBACO SALES|COCKAGE CHARGES")
    +[(135,"TOTAL F & B REVENUE","total"),(137,"COST OF SALES","heading")]
    +section(139,"FOOD|BEVERAGE|STOCK W/OFF")+[(142,"TOTAL BEVERAGE COST","total")]
    +section(143,"TOBACO COST")+[(145,"TOTAL F & B COST OF SALES","total")]
    +section(147,"CASUAL LABOUR|SALARIES & WAGES")+[(150,"TOTAL SALARIES & WAGES","total")]
    +section(152,"EMPL BENEFITS- NSSF CO CONTR|EMPLOYEE MEALS|LEAVE TRANSPORT/VACATION|BAGAGGE ALLOWANCE|OUT OF STATION ALLOWANCE|REPATRIATION ALLOWANCE|TRANSFER ALLOWANCE|STAFF INCENTIVES|GRATUITY|UNIFORM|RECRUITMENT & RELOCATION EXPENSES|HOUSE ALLOWANCE & RENT")
    +[(165,"TOTAL BENEFITS","total"),(166,"TOTAL LABOUR","total"),(168,"OPERATING EXPENSES","heading")]
    +section(169,"GLASS|CHINA|SILVER|LINEN|UNIFORM-LAUNDRY|LAUNDRY CHARGES|CLEANING SUPPLIES|DECORATION|MUSIC & ENTERTAINMENT|GUEST SUPPLIES|FUEL, GAS  & ICE|CHARCOAL|PRINTING AND STATIONERY|KITCHEN & RESTAURENT|KITCHEN UTENSIL|TELEPHONE EXPENSES|INTERNET/EMAIL|TRANSPORTATION CHARGES|VEHICLE OPERATIONS -FUEL EXP|TRAVEL & ENTERTAINMENT|LICENSES|FIREWOOD|LOADING AND OFF LOADING CHARGES|FOOD HANDLERS EXAMN FEE")
    +[(193,"TOTAL OPERATING EXP","total"),(195,"DEPT PROFIT/LOSS","total")]
)
from .profitability_extra_schedules import EXTRA_SCHEDULES, direct_values, denominator
SCHEDULES={26:ROOM_ROWS,27:FB_ROWS,**EXTRA_SCHEDULES}

def detail_denominator(dept,result):
    if dept in (26,27):
        return result[75 if dept==26 else 135]
    return denominator(dept,result)

def detail_values(dept,mapping,amounts,summary):
    if dept in EXTRA_SCHEDULES:
        return direct_values(dept,mapping,amounts,summary)
    rows=SCHEDULES[dept]
    result={row:ZERO for row,_,kind in rows if kind!="heading"}
    leaves={row for row,_,kind in rows if kind=="value"}
    rev=set(range(61,75))&leaves if dept==26 else set(range(129,135))
    missing=[]
    for code,kind,debit,credit in amounts:
        rule=mapping[code]
        if (kind=="revenue" and rule.get("department")==dept) or (kind=="expense" and rule["row"]==dept):
            if debit==credit:
                continue
            row=rule.get("detail_row")
            if type(row) is not int or row not in leaves or (kind=="revenue")!=(row in rev):
                missing.append(code)
                continue
            result[row]+=credit-debit if kind=="revenue" else debit-credit
    if missing:
        return None,"Missing or invalid departmental detail mapping: "+", ".join(sorted(set(missing)))
    def total(row,keys):
        result[row]=sum((result[k] for k in keys if k in result),ZERO)
    if dept==26:
        total(75,rev);total(80,range(77,79));total(96,range(82,95));total(97,(80,96))
        total(124,range(100,123));result[125]=result[75]-result[97]-result[124];net=result[125]
    else:
        total(135,rev);total(142,(140,141));total(145,(139,142,143));total(150,(147,148))
        total(165,range(152,164));total(166,(150,165));total(193,range(169,193))
        result[195]=result[135]-result[145]-result[166]-result[193];net=result[195]
    if net!=summary[dept]:
        return None,"Departmental profit does not reconcile to summary."
    return result,"Department schedule reconciles to summary."
