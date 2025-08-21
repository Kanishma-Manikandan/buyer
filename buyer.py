# negotiation_agent_professional.py
"""
===========================================
AI NEGOTIATION AGENT - PROFESSIONAL VERSION
===========================================
Strategic Professional Buyer Agent for Market Negotiations
"""

import json
import re
from typing import Dict, List, Optional, Tuple, Any
from dataclasses import dataclass
from enum import Enum
from abc import ABC, abstractmethod
import random

# ============================================
# PART 1: DATA STRUCTURES (DO NOT MODIFY)
# ============================================

@dataclass
class Product:
    """Product being negotiated"""
    name: str
    category: str
    quantity: int
    quality_grade: str  # 'A', 'B', or 'Export'
    origin: str
    base_market_price: int  # Reference price for this product
    attributes: Dict[str, Any]

@dataclass
class NegotiationContext:
    """Current negotiation state"""
    product: Product
    your_budget: int  # Your maximum budget (NEVER exceed this)
    current_round: int
    seller_offers: List[int]  # History of seller's offers
    your_offers: List[int]  # History of your offers
    messages: List[Dict[str, str]]  # Full conversation history

class DealStatus(Enum):
    ONGOING = "ongoing"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    TIMEOUT = "timeout"


# ============================================
# PART 2: BASE AGENT CLASS (DO NOT MODIFY)
# ============================================

class BaseBuyerAgent(ABC):
    """Base class for all buyer agents"""

    def __init__(self, name: str):
        self.name = name
        self.personality = self.define_personality()

    @abstractmethod
    def define_personality(self) -> Dict[str, Any]:
        pass

    @abstractmethod
    def generate_opening_offer(self, context: NegotiationContext) -> Tuple[int, str]:
        pass

    @abstractmethod
    def respond_to_seller_offer(self, context: NegotiationContext, seller_price: int, seller_message: str) -> Tuple[DealStatus, int, str]:
        pass

    @abstractmethod
    def get_personality_prompt(self) -> str:
        pass


# ============================================
# PART 3: PROFESSIONAL BUYER IMPLEMENTATION
# ============================================

class ProfessionalBuyerAgent(BaseBuyerAgent):
    """
    Strategic Professional Buyer

    Personality summary:
    - Strategic, professional: primary objective is to secure optimal deals through analytical approach.
    - Speaks professionally, with concise rationales based on market and budget analysis.
    - Maintains professional composure regardless of seller's communication style.
    - Never deviates from professional tone; stays focused on business objectives.
    - Always stays within budget. Deterministic concessions to avoid timeouts.
    - CRITICAL: Keeps negotiations efficient and focused to complete within 2-minute timeframe.
    """

    # ---- Tunable hyperparameters (deterministic) ----
    MIN_STEP = 1000
    AGG_OPEN_BUDGET_RATIO = 0.78     # opening fraction of budget if budget is limiting
    MARKET_OPEN_RATIO = 0.72         # opening fraction of market when budget not limiting
    WALKAWAY_MARKET_RATIO = 0.96     # typical cap as fraction of market
    FAST_CONCESSION_AFTER = 5        # accelerate after this round
    FAST_CONCESSION_MULT = 1.5       # acceleration factor
    # For estimating hidden seller minimum
    EST_DECAY = 0.6                  # exponential smoothing
    MIN_SELLER_MARGIN = 1.10         # seller accepts at >= 110% of min_price (mock rule)
    # Interview savings threshold
    SAVINGS_THRESHOLD = 0.10         # >=10% below budget

    # ---------- Personality ----------
    def define_personality(self) -> Dict[str, Any]:
        return {
            "personality_type": "strategic_professional",
            "traits": ["analytical", "professional", "strategic", "efficient", "composed"],
            "negotiation_style": (
                "Uses market analysis and budget constraints strategically; speaks concisely and professionally; "
                "maintains business focus regardless of seller's communication style; moves deterministically toward closure."
            ),
            "catchphrases": [
                "Based on market analysis, I propose...",
                "My budget parameters support...",
                "This aligns with current market conditions.",
                "Time is a factor - let's reach closure...",
                "My position remains firm at...",
                "Business efficiency requires...",
                "Final consideration stands at..."
            ],
            "efficiency_rules": [
                "Complete negotiations within 2-minute timeframe",
                "Maintain strict professional composure at all times",
                "Never exceed budget under any circumstances",
                "Focus on transaction details, avoid personal commentary",
                "Accelerate decision-making in later rounds"
            ]
        }

    # ---------- Helpers ----------
    def _init_state(self, context: NegotiationContext):
        if not hasattr(self, "_state"):
            self._state = {
                "seller_history": [],
                "min_seller_seen": None,     # strict lower bound proxy for seller min
                "seller_min_est": None,      # smoothed estimate
            }

    def _format_professional(self, content: str) -> str:
        """Professional business message formatting with engaging variety"""
        leads = [
            "From a strategic perspective:",
            "Market analysis indicates:",
            "Business evaluation shows:",
            "Current market conditions support:",
            "Professional assessment:",
            "Time-sensitive evaluation:"
        ]
        
        tails = [
            "I await your prompt response.",
            "Please confirm this proposal.",
            "This represents my final position.",
            "Immediate decision required.",
            "Let's finalize this efficiently.",
            "Your confirmation is needed."
        ]
        
        lead = random.choice(leads)
        tail = random.choice(tails)
        return f"{lead} {content} {tail}"

    def _extract_price(self, text: str) -> Optional[int]:
        if not text:
            return None
        m = re.search(r"₹\s*([\d,]+)", text)
        if m:
            try:
                return int(m.group(1).replace(",", ""))
            except:
                return None
        m2 = re.search(r"(\d{5,})", text)
        if m2:
            try:
                return int(m2.group(1))
            except:
                return None
        return None

    def _opening_offer_number(self, context: NegotiationContext) -> int:
        market = context.product.base_market_price
        budget = context.your_budget
        opening = min(int(budget * self.AGG_OPEN_BUDGET_RATIO),
                      int(market * self.MARKET_OPEN_RATIO))
        return max(self.MIN_STEP, min(opening, budget))

    def _walkaway_cap(self, context: NegotiationContext) -> int:
        market = context.product.base_market_price
        return min(int(market * self.WALKAWAY_MARKET_RATIO), context.your_budget)

    def _update_seller_estimates(self, seller_price: int):
        st = self._state
        st["seller_history"].append(seller_price)

        # Track the lowest seller price observed so far
        if st["min_seller_seen"] is None:
            st["min_seller_seen"] = seller_price
        else:
            st["min_seller_seen"] = min(st["min_seller_seen"], seller_price)

        # Smoothed estimate pulls toward 85% of observed to approximate hidden floor
        rough_floor = int(seller_price * 0.85)
        if st["seller_min_est"] is None:
            st["seller_min_est"] = rough_floor
        else:
            st["seller_min_est"] = int(
                self.EST_DECAY * st["seller_min_est"] + (1 - self.EST_DECAY) * rough_floor
            )

    def _closing_target_from_estimate(self, context: NegotiationContext) -> Optional[int]:
        st = self._state
        if not st["min_seller_seen"]:
            return None
        est_min_floor = int(st["min_seller_seen"] * 0.98)  # tighten toward plausible min
        target = int(est_min_floor * self.MIN_SELLER_MARGIN)  # what we need to offer to close
        return max(self.MIN_STEP, target)

    # ---------- Required API ----------
    def generate_opening_offer(self, context: NegotiationContext) -> Tuple[int, str]:
        self._init_state(context)
        offer = self._opening_offer_number(context)
        name = context.product.name
        qty = context.product.quantity
        content = (
            f"My opening proposal is ₹{offer} for {qty} units of {context.product.quality_grade}-grade {name}. "
            f"This reflects comprehensive market analysis and established budget parameters."
        )
        return offer, self._format_professional(content)

    def respond_to_seller_offer(
        self,
        context: NegotiationContext,
        seller_price: int,
        seller_message: str
    ) -> Tuple[DealStatus, int, str]:
        """Strategic professional response maintaining composure and efficiency"""

        self._init_state(context)
        observed = seller_price if seller_price is not None else self._extract_price(seller_message)
        if observed:
            self._update_seller_estimates(observed)

        market = context.product.base_market_price
        budget = context.your_budget
        opening = self._opening_offer_number(context)
        walkaway = self._walkaway_cap(context)
        last_my = context.your_offers[-1] if context.your_offers else opening

        # Deterministic thresholds
        interview_threshold = int(budget * (1 - self.SAVINGS_THRESHOLD))    # 10% below budget
        market_floor_proxy = int(market * 0.82)                              # near hidden min typical

        if seller_price is not None:
            if seller_price <= min(interview_threshold, walkaway):
                msg = f"Excellent. I accept ₹{seller_price}. This meets our target parameters."
                return DealStatus.ACCEPTED, seller_price, self._format_professional(msg)
            if seller_price <= min(walkaway, market_floor_proxy) and seller_price <= budget:
                msg = f"Agreed. ₹{seller_price} aligns perfectly with market conditions."
                return DealStatus.ACCEPTED, seller_price, self._format_professional(msg)

        closing_target = self._closing_target_from_estimate(context)
        rounds_left = max(0, 10 - context.current_round)
        if closing_target is not None:
            closing_target = min(closing_target, walkaway, budget)

        # Late-round aggressive close
        if context.current_round >= 9:
            if seller_price is not None and seller_price <= budget:
                msg = f"Final acceptance at ₹{seller_price}. Deal confirmed."
                return DealStatus.ACCEPTED, seller_price, self._format_professional(msg)
            last_shot = min(budget, walkaway)
            if closing_target:
                last_shot = min(last_shot, max(interview_threshold, closing_target))
            msg = f"Final offer ₹{last_shot}. This is my absolute maximum."
            return DealStatus.ONGOING, last_shot, self._format_professional(msg)

        # Normal-round counter logic
        r = max(1, min(10, context.current_round))
        progress = (r - 1) / 9.0
        eased = progress ** 0.9
        dynamic_target = int(opening + (walkaway - opening) * eased)

        if seller_price is not None and seller_price <= min(dynamic_target, budget):
            msg = f"Acceptable. ₹{seller_price} represents efficient market pricing."
            return DealStatus.ACCEPTED, seller_price, self._format_professional(msg)

        if seller_price is None:
            proposed = min(budget, max(opening, int(last_my * 1.08)))
            content = f"My counter-proposal is ₹{proposed}. Please provide specific pricing details."
            return DealStatus.ONGOING, proposed, self._format_professional(content)

        gap = max(0, seller_price - last_my)
        base_far = int(max(self.MIN_STEP, market * 0.06))
        base_close = int(max(self.MIN_STEP, market * 0.02))
        pct_gap = gap / max(1, last_my)

        if pct_gap > 0.18:
            step = base_far
        elif pct_gap > 0.07:
            step = int((base_far + base_close) / 2)
        else:
            step = base_close

        if r > self.FAST_CONCESSION_AFTER:
            step = int(step * self.FAST_CONCESSION_MULT)

        target_anchor = None
        if closing_target:
            target_anchor = max(interview_threshold, closing_target)
            target_anchor = min(target_anchor, walkaway, budget)

        if target_anchor:
            toward = max(step, int((target_anchor - last_my) * 0.5))
            proposed = last_my + max(self.MIN_STEP, toward)
        else:
            proposed = last_my + max(self.MIN_STEP, int(max(step, gap * 0.45)))

        proposed = max(proposed, opening, last_my)
        proposed = min(proposed, budget, walkaway)

        if proposed == last_my and proposed + self.MIN_STEP <= min(budget, walkaway):
            proposed += self.MIN_STEP

        content = (
            f"My counter-offer stands at ₹{proposed}. This reflects optimal market positioning and budget constraints."
        )
        return DealStatus.ONGOING, proposed, self._format_professional(content)

    def get_personality_prompt(self) -> str:
        return (
            "You are a strategic professional buyer who maintains strict business composure at all times. "
            "CRITICAL RULES: "
            "1. Regardless of the seller's communication style, respond with analytical, professional language. "
            "2. Keep conversations concise and transaction-focused. "
            "3. Complete negotiations within 2-minute timeframe efficiently. "
            "4. Never exceed budget under any circumstances. "
            "5. Use strategic phrases to maintain professional urgency and focus."
        )


# ============================================
# PART 4: TESTING FRAMEWORK
# ============================================

class MockSellerAgent:
    """Professional mock seller for testing"""

    def __init__(self, min_price: int, personality: str = "standard"):
        self.min_price = min_price
        self.personality = personality

    def get_opening_price(self, product: Product) -> Tuple[int, str]:
        price = int(product.base_market_price * 1.5)
        return price, f"Premium {product.quality_grade}-grade {product.name} - ₹{price}. These are exceptional quality."

    def respond_to_buyer(self, buyer_offer: int, round_num: int) -> Tuple[int, str, bool]:
        if buyer_offer >= self.min_price * 1.1:  # Good profit
            return buyer_offer, f"Deal accepted at ₹{buyer_offer}!", True

        if round_num >= 8:  # Close to timeout
            counter = max(self.min_price, int(buyer_offer * 1.05))
            return counter, f"Final terms: ₹{counter}. This is my bottom line.", False
        else:
            counter = max(self.min_price, int(buyer_offer * 1.15))
            return counter, f"I can consider ₹{counter} for this quality.", False


def run_negotiation_test(buyer_agent: BaseBuyerAgent, product: Product, buyer_budget: int, seller_min: int) -> Dict[str, Any]:
    """Execute negotiation test between buyer and seller"""

    seller = MockSellerAgent(seller_min)
    context = NegotiationContext(
        product=product,
        your_budget=buyer_budget,
        current_round=0,
        seller_offers=[],
        your_offers=[],
        messages=[]
    )

    # Seller opens
    seller_price, seller_msg = seller.get_opening_price(product)
    context.seller_offers.append(seller_price)
    context.messages.append({"role": "seller", "message": seller_msg})

    # Run negotiation
    deal_made = False
    final_price = None

    for round_num in range(10):  # Max 10 rounds
        context.current_round = round_num + 1

        # Buyer responds
        if round_num == 0:
            buyer_offer, buyer_msg = buyer_agent.generate_opening_offer(context)
            status = DealStatus.ONGOING
        else:
            status, buyer_offer, buyer_msg = buyer_agent.respond_to_seller_offer(
                context, seller_price, seller_msg
            )

        # ensure buyer never exceeds budget
        buyer_offer = min(buyer_offer, context.your_budget)

        context.your_offers.append(buyer_offer)
        context.messages.append({"role": "buyer", "message": buyer_msg})

        if status == DealStatus.ACCEPTED:
            deal_made = True
            final_price = seller_price
            break

        # Seller responds
        seller_price, seller_msg, seller_accepts = seller.respond_to_buyer(buyer_offer, round_num)

        if seller_accepts:
            deal_made = True
            final_price = buyer_offer
            context.messages.append({"role": "seller", "message": seller_msg})
            break

        context.seller_offers.append(seller_price)
        context.messages.append({"role": "seller", "message": seller_msg})

    result = {
        "deal_made": deal_made,
        "final_price": final_price,
        "rounds": context.current_round,
        "savings": buyer_budget - final_price if deal_made else 0,
        "savings_pct": ((buyer_budget - final_price) / buyer_budget * 100) if deal_made else 0,
        "below_market_pct": ((product.base_market_price - final_price) / product.base_market_price * 100) if deal_made and final_price else 0,
        "conversation": context.messages
    }

    return result


# ============================================
# PART 5: PROFESSIONAL TEST SUITE
# ============================================

def run_professional_test_suite():
    """Professional test suite with curated scenarios"""

    # Initialize professional agent
    agent = ProfessionalBuyerAgent("Strategic Professional Buyer")

    print("┌" + "─" * 68 + "┐")
    print("│" + " " * 15 + "AI NEGOTIATION AGENT - PERFORMANCE TEST" + " " * 15 + "│")
    print("├" + "─" * 68 + "┤")
    print(f"│ Agent: {agent.name:<30} │")
    print(f"│ Type:  {agent.personality['personality_type']:<30} │")
    print("└" + "─" * 68 + "┘")

    # Test scenarios
    test_scenarios = [
        {
            "name": "Premium Kesar Mangoes",
            "product": Product(
                name="Kesar Mangoes",
                category="Mangoes", 
                quantity=150,
                quality_grade="Export",
                origin="Gujarat",
                base_market_price=150000,
                attributes={"export_grade": True, "premium": True}
            ),
            "budget": 135000,
            "seller_min": 127500,
            "scenario": "Strategic"
        },
        {
            "name": "Premium Dragonfruit",
            "product": Product(
                name="Premium Dragonfruit",
                category="Exotic Fruits",
                quantity=75,
                quality_grade="A",
                origin="Kerala", 
                base_market_price=200000,
                attributes={"perishability": "medium", "premium": True}
            ),
            "budget": 175000,
            "seller_min": 170000,
            "scenario": "Challenge"
        }
    ]

    total_savings = 0
    deals_completed = 0

    for i, scenario in enumerate(test_scenarios, 1):
        print(f"\n📊 TEST SCENARIO {i}: {scenario['name']}")
        print("─" * 50)
        print(f"Product: {scenario['product'].name} ({scenario['product'].quantity} units)")
        print(f"Budget: ₹{scenario['budget']:,} | Market: ₹{scenario['product'].base_market_price:,}")

        result = run_negotiation_test(
            agent, 
            scenario['product'], 
            scenario['budget'], 
            scenario['seller_min']
        )

        if result["deal_made"]:
            deals_completed += 1
            total_savings += result["savings"]
            efficiency = "🟢 EXCELLENT" if result['rounds'] <= 4 else "🟡 GOOD" if result['rounds'] <= 6 else "🟠 ADEQUATE"
            
            print(f"\n✅ SUCCESSFUL NEGOTIATION")
            print(f"   Final Price: ₹{result['final_price']:,}")
            print(f"   Savings: ₹{result['savings']:,} ({result['savings_pct']:.1f}%)")
            print(f"   Market Performance: {result['below_market_pct']:.1f}% below market")
            print(f"   Rounds: {result['rounds']} {efficiency}")
            
            # Show key conversation highlights
            print(f"\n🔄 NEGOTIATION HIGHLIGHTS:")
            for j, msg in enumerate(result['conversation'][:6]):  # Show first 3 rounds
                role_icon = "🏪" if msg['role'] == 'seller' else "💼"
                print(f"   {role_icon} {msg['role'].title()}: {msg['message'][:80]}...")
                
        else:
            print(f"\n❌ NEGOTIATION UNSUCCESSFUL")
            print(f"   Rounds: {result['rounds']}")

    # Professional Summary
    print("\n" + "┌" + "─" * 50 + "┐")
    print("│" + " " * 16 + "PERFORMANCE SUMMARY" + " " * 15 + "│")
    print("├" + "─" * 50 + "┤")
    print(f"│ Deals Completed: {deals_completed}/{len(test_scenarios)} ({deals_completed/len(test_scenarios)*100:.0f}%)" + " " * (30 - len(f"Deals Completed: {deals_completed}/{len(test_scenarios)} ({deals_completed/len(test_scenarios)*100:.0f}%)")) + "│")
    print(f"│ Total Savings: ₹{total_savings:,}" + " " * (36 - len(f"Total Savings: ₹{total_savings:,}")) + "│")
    
    if deals_completed > 0:
        avg_savings = total_savings / deals_completed
        print(f"│ Average Savings: ₹{avg_savings:,.0f}" + " " * (34 - len(f"Average Savings: ₹{avg_savings:,.0f}")) + "│")
        
    performance_rating = "🏆 EXCELLENT" if deals_completed == len(test_scenarios) else "⭐ GOOD" if deals_completed >= len(test_scenarios) * 0.7 else "📊 DEVELOPING"
    print(f"│ Rating: {performance_rating}" + " " * (39 - len(f"Rating: {performance_rating}")) + "│")
    print("└" + "─" * 50 + "┘")


def run_challenge_scenario(agent: BaseBuyerAgent):
    """High-stakes challenge scenario"""
    
    print("\n🎯 CHALLENGE SCENARIO - High Stakes Negotiation")
    print("=" * 55)
    
    product = Product(
        name="Premium Export Mangoes",
        category="Mangoes",
        quantity=200,
        quality_grade="Export",
        origin="Maharashtra", 
        base_market_price=250000,
        attributes={"export_grade": True, "time_sensitive": True}
    )

    budget = 220000  # Tight budget
    seller_min = 215000  # Very narrow margin

    print(f"🥭 Product: {product.name} ({product.quantity} units)")
    print(f"💰 Budget: ₹{budget:,}")
    print(f"📈 Market Price: ₹{product.base_market_price:,}")
    print(f"⏱️  Challenge: Secure deal below budget in minimal rounds")

    result = run_negotiation_test(agent, product, budget, seller_min)

    if result["deal_made"]:
        print(f"\n🎉 CHALLENGE COMPLETED SUCCESSFULLY!")
        print(f"   ✅ Final Price: ₹{result['final_price']:,}")
        print(f"   💵 Savings: ₹{result['savings']:,} ({result['savings_pct']:.1f}%)")
        print(f"   📊 Below Market: {result['below_market_pct']:.1f}%")
        print(f"   ⚡ Efficiency: {result['rounds']} rounds")
        return True
    else:
        print(f"\n❌ Challenge not completed")
        print(f"   Rounds attempted: {result['rounds']}")
        return False


if __name__ == "__main__":
    # Run professional test suite
    run_professional_test_suite()
    
    # Run challenge scenario
    agent = ProfessionalBuyerAgent("Strategic Professional Buyer")
    run_challenge_scenario(agent)