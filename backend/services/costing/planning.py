"""Non-binding user-entered planning rates; never authorizes provider calls."""
from decimal import Decimal, ROUND_CEILING
from ...models import PlanningRates
from ...schemas import PlanningRatesWrite


def rates_for(db):
    row=db.get(PlanningRates,1)
    return PlanningRatesWrite.model_validate_json(row.rates_json if row else '{}')


def estimate(rates, plan, image_count, *, llm_tokens=None, video_seconds=None, sound_seconds=None):
    quantities={'language_model':llm_tokens,'voice':sum(len(segment.text) for scene in plan.scenes for segment in scene.segments),
                'image':image_count,'video':video_seconds,'sound':sound_seconds}
    prices={'language_model':rates.llm_per_1000_tokens,'voice':rates.voice_per_1000_characters,
            'image':rates.image_per_image,'video':rates.video_per_second,'sound':rates.sound_per_second}
    divisor={'language_model':1000,'voice':1000,'image':1,'video':1,'sound':1}
    categories={}
    for name,quantity in quantities.items():
        price=prices[name]
        if price is None or quantity is None:
            categories[name]={'estimated_micros':None,'status':'not estimated','quantity':quantity}
        else:
            total=price*Decimal(str(quantity))*Decimal(1000000)/Decimal(divisor[name])
            categories[name]={'estimated_micros':int(total.to_integral_value(rounding=ROUND_CEILING)),
                              'status':'user-supplied planning estimate','quantity':quantity}
    known=[item['estimated_micros'] for item in categories.values() if item['estimated_micros'] is not None]
    return {'category_estimates':categories,'partial_planning_total_micros':sum(known),
            'total_estimate_complete':len(known)==len(categories)}
