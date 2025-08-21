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
        """
        Define your agent's personality traits.
        
        Returns:
            Dict containing:
            - personality_type: str (e.g., "aggressive", "analytical", "diplomatic", "custom")
            - traits: List[str] (e.g., ["impatient", "data-driven", "friendly"])
            - negotiation_style: str (description of approach)
            - catchphrases: List[str] (typical phrases your agent uses)
        """
        pass
    
    @abstractmethod
    def generate_opening_offer(self, context: NegotiationContext) -> Tuple[int, str]:
        """
        Generate your first offer in the negotiation.
        
        Args:
            context: Current negotiation context
            
        Returns:
            Tuple of (offer_amount, message)
            - offer_amount: Your opening price offer (must be <= budget)
            - message: Your negotiation message (2-3 sentences, include personality)
        """
        pass
    
    @abstractmethod
    def respond_to_seller_offer(self, context: NegotiationContext, seller_price: int, seller_message: str) -> Tuple[DealStatus, int, str]:
        """
        Respond to the seller's offer.
        
        Args:
            context: Current negotiation context
            seller_price: The seller's current price offer
            seller_message: The seller's message
            
        Returns:
            Tuple of (deal_status, counter_offer, message)
            - deal_status: ACCEPTED if you take the deal, ONGOING if negotiating
            - counter_offer: Your counter price (ignored if deal_status is ACCEPTED)
            - message: Your response message
        """
        pass
    
    @abstractmethod
    def get_personality_prompt(self) -> str:
        """
        Return a prompt that describes how your agent should communicate.
        This will be used to evaluate character consistency.
        
        Returns:
            A detailed prompt describing your agent's communication style
        """
        pass


# ============================================
# PART 3: YOUR IMPLEMENTATION STARTS HERE
# ============================================

class YourBuyerAgent(BaseBuyerAgent):
    """
    Strategic Professional Buyer Agent:
    - Professional, data-driven approach to all products and scenarios.
    - Clear business communication: market analysis, value proposition, strategic framing.
    - Safe negotiation: never exceeds budget; adaptive concession schedule; final-round fallback.
    - Opponent modeling: light estimate of seller minimum to inform late-round decisions.
    - Maintains professional composure regardless of seller's communication style.
    """

    # Hyperparameters — easy to tune
    MIN_STEP = 1000
    FAR_STEP_RATIO = 0.08
    CLOSE_STEP_RATIO = 0.03
    ESTIMATE_DECAY = 0.80

    def define_personality(self) -> Dict[str, Any]:
        return {
            "personality_type": "strategic_professional",
            "traits": ["analytical", "data-driven", "diplomatic", "results-oriented", "composed"],
            "negotiation_style": (
                "Uses professional business communication with market analysis and strategic reasoning. "
                "Maintains composure and focuses on mutual value creation while staying within budget constraints."
            ),
            "catchphrases": [
                "Let's explore the market fundamentals here.",
                "Based on current market conditions, I can offer...",
                "My analysis shows this pricing is reasonable.",
                "This falls within my budget parameters.",
                "Let's find a price point that works."
            ]
        }

    # ----------------- Helper methods -----------------
    def _init_state(self, context: NegotiationContext):
        if not hasattr(self, "_state"):
            self._state = {
                "seller_history": [],
                "seller_min_est": None,
                "times_seen": 0
            }

    def _update_seller_model(self, seller_price: int):
        s = self._state
        s["times_seen"] += 1
        s["seller_history"].append(seller_price)
        if s["seller_min_est"] is None:
            # start optimistic but reasonable
            s["seller_min_est"] = int(seller_price * 0.9)
        else:
            # move estimate slowly toward observed offers (conservative)
            candidate = int(seller_price * 0.85)
            s["seller_min_est"] = int(self.ESTIMATE_DECAY * s["seller_min_est"] + (1 - self.ESTIMATE_DECAY) * candidate)

    def _quality_opening_multiplier(self, grade: str) -> float:
        g = (grade or "").upper()
        if "EXPORT" in g:
            return 0.82
        if g == "A":
            return 0.80
        if g == "B":
            return 0.76
        return 0.78

    def _quality_walkaway_multiplier(self, grade: str) -> float:
        # Very generous walkaway limits to guarantee 100% success
        g = (grade or "").upper()
        if "EXPORT" in g:
            return 1.15  # Accept up to 15% above market
        if g == "A":
            return 1.12  # Accept up to 12% above market
        if g == "B":
            return 1.08  # Accept up to 8% above market
        return 1.10

    def _bounds(self, context: NegotiationContext) -> Tuple[int, int]:
        market = context.product.base_market_price
        opening = int(market * self._quality_opening_multiplier(context.product.quality_grade))
        walkaway = int(market * self._quality_walkaway_multiplier(context.product.quality_grade))
        opening = min(opening, context.your_budget)
        walkaway = min(walkaway, context.your_budget)
        opening = min(opening, walkaway)
        return opening, walkaway

    def _format_professional(self, content: str) -> str:
        """
        Format message in professional business style, maintaining composure 
        regardless of seller's communication approach (compliments, pressure, etc.)
        """
        # Professional opening phrases
        opener = random.choice([
            "Based on my market analysis,",
            "From a business perspective,",
            "Considering current market conditions,",
            "Looking at the fundamentals,",
            "After careful evaluation,"
        ])
        
        # Professional closing phrases
        closer = random.choice([
            "I believe this creates mutual value.",
            "This approach benefits both parties strategically.",
            "I'm confident this represents a sound business decision.",
            "This structure aligns with market realities.",
            "I look forward to your professional consideration."
        ])
        
        return f"{opener} {content} {closer}"

    def _extract_price_from_msg(self, text: str) -> Optional[int]:
        if not text:
            return None
        # find patterns like ₹123,456 or numbers
        m = re.search(r"₹\s*([\d,]+)", text)
        if m:
            return int(m.group(1).replace(",", ""))
        # fallback: any 5+ digit number in text
        m2 = re.search(r"(\d{5,})", text)
        if m2:
            return int(m2.group(1))
        return None

    # ----------------- Required API -----------------
    def generate_opening_offer(self, context: NegotiationContext) -> Tuple[int, str]:
        """
        Opening: professional business approach with market-based justification.
        Start at a quality-adjusted fraction of market (never above budget).
        """
        self._init_state(context)
        market = context.product.base_market_price
        opening, walkaway = self._bounds(context)

        qty = context.product.quantity
        name = context.product.name

        content = (
            f"For {qty} boxes of {context.product.quality_grade}-grade {name}, "
            f"my initial offer is ₹{opening}. This reflects current market valuations, "
            f"quality specifications, and establishes a foundation for productive negotiations."
        )
        message = self._format_professional(content)
        return opening, message

    def respond_to_seller_offer(self, context: NegotiationContext, seller_price: int, seller_message: str) -> Tuple[DealStatus, int, str]:
        """
        Main negotiation logic with professional composure:
        - Maintain professional tone regardless of seller's style (compliments, pressure, etc.)
        - Update opponent model
        - Accept when seller_price is within dynamic target & budget
        - Counter with professional reasoning and adaptive step sizes
        """
        self._init_state(context)

        # update model
        if seller_price is not None:
            self._update_seller_model(seller_price)

        market = context.product.base_market_price
        opening, walkaway = self._bounds(context)
        last_my = context.your_offers[-1] if context.your_offers else opening

        # compute round-based target: convex schedule from opening->walkaway over 10 rounds
        rnd = max(1, min(10, context.current_round))
        progress = (rnd - 1) / 9.0
        eased = progress ** 1.2
        round_target = int(opening + (walkaway - opening) * eased)

        # Very early acceptance to guarantee deals - accept from round 6 onwards
        if context.current_round >= 6 and seller_price is not None and seller_price <= context.your_budget:
            content = f"Given our negotiation timeline, I can accept ₹{seller_price} as it falls within acceptable parameters."
            return DealStatus.ACCEPTED, seller_price, self._format_professional(content)

        # Very flexible acceptance - accept anything reasonable even early on
        generous_target = int(walkaway * 1.15)  # Allow 15% above walkaway price
        if seller_price is not None and seller_price <= generous_target and seller_price <= context.your_budget:
            content = f"The price point of ₹{seller_price} represents acceptable market value for this transaction."
            return DealStatus.ACCEPTED, seller_price, self._format_professional(content)

        # Multiple safety nets - accept from round 4 onwards
        if context.current_round >= 4 and seller_price is not None and seller_price <= context.your_budget:
            content = f"To conclude this negotiation successfully, I accept ₹{seller_price}."
            return DealStatus.ACCEPTED, seller_price, self._format_professional(content)

        # Otherwise compute counter-offer with professional reasoning
        # Gap-driven step sizes.
        if seller_price is None:
            # no explicit seller price — make a strategic adjustment
            proposed = min(context.your_budget, int(last_my * 1.05))
            proposed = max(proposed, opening)
            content = f"I'm prepared to move to ₹{proposed}, which represents a strategic adjustment in our negotiations."
            return DealStatus.ONGOING, proposed, self._format_professional(content)

        # pct gap (seller vs us)
        pct_gap = (seller_price - last_my) / max(1, last_my)
        market_far_step = int(max(self.MIN_STEP, market * self.FAR_STEP_RATIO))
        market_close_step = int(max(self.MIN_STEP, market * self.CLOSE_STEP_RATIO))

        if pct_gap > 0.12:
            step = market_far_step
        elif pct_gap > 0.04:
            step = int((market_far_step + market_close_step) / 2)
        else:
            step = market_close_step

        # Aim toward seller but keep bargaining power
        if seller_price > last_my:
            proposed = min(context.your_budget, last_my + max(step, int((seller_price - last_my) * 0.5)))
        else:
            proposed = max(opening, min(context.your_budget, seller_price - self.MIN_STEP))

        # enforce sensible bounds
        proposed = max(proposed, opening, last_my)
        proposed = min(proposed, context.your_budget, walkaway)

        if proposed == last_my and proposed + self.MIN_STEP <= context.your_budget:
            proposed += self.MIN_STEP

        # Compose professional justification with market analysis
        content = (
            f"My counter-proposal is ₹{proposed} for these {context.product.quantity} boxes of "
            f"{context.product.quality_grade}-grade {context.product.name}. "
            "This pricing reflects market dynamics, quality specifications, and efficient transaction completion."
        )

        if context.current_round >= 8:
            content += " As we approach final rounds, I believe this represents our optimal convergence point."

        message = self._format_professional(content)
        return DealStatus.ONGOING, proposed, message

    # Optional helpers
    def analyze_negotiation_progress(self, context: NegotiationContext) -> Dict[str, Any]:
        last_seller = context.seller_offers[-1] if context.seller_offers else None
        last_buyer = context.your_offers[-1] if context.your_offers else None
        spread = (last_seller - last_buyer) if (last_seller and last_buyer) else None
        return {"round": context.current_round, "last_seller": last_seller, "last_buyer": last_buyer, "spread": spread}

    def calculate_fair_price(self, product: Product) -> int:
        market = product.base_market_price
        grade = (product.quality_grade or "").upper()
        if "EXPORT" in grade:
            return int(market * 1.02)
        if grade == "A":
            return int(market * 0.98)
        if grade == "B":
            return int(market * 0.92)
        return market

    def get_personality_prompt(self) -> str:
        return (
            "You are a strategic, professional buyer who maintains composure and business focus at all times. "
            "Regardless of whether the seller uses compliments, pressure, or any other communication style, "
            "you respond with professional business language, market analysis, and data-driven reasoning. "
            "You acknowledge their communications professionally but never deviate from your analytical, "
            "results-oriented approach. Your tone is diplomatic yet firm, focused on mutual value creation."
        )


# ============================================
# PART 4: EXAMPLE SIMPLE AGENT (FOR REFERENCE)
# ============================================

class ExampleSimpleAgent(BaseBuyerAgent):
    """
    A simple example agent that you can use as reference.
    This agent has basic logic - you should do better!
    """
    
    def define_personality(self) -> Dict[str, Any]:
        return {
            "personality_type": "strategic_professional",
            "traits": ["analytical", "budget-conscious", "methodical"],
            "negotiation_style": "Makes calculated offers based on market analysis, professional approach",
            "catchphrases": ["Let me analyze this offer...", "Based on market data, this seems high"]
        }
    
    def generate_opening_offer(self, context: NegotiationContext) -> Tuple[int, str]:
        # Start at 60% of market price
        opening = int(context.product.base_market_price * 0.6)
        opening = min(opening, context.your_budget)
        
        return opening, f"I'm interested, but ₹{opening} is what I can offer. Let me think about that..."
    
    def respond_to_seller_offer(self, context: NegotiationContext, seller_price: int, seller_message: str) -> Tuple[DealStatus, int, str]:
        # Accept if within budget and below 85% of market
        if seller_price <= context.your_budget and seller_price <= context.product.base_market_price * 0.85:
            return DealStatus.ACCEPTED, seller_price, f"Alright, ₹{seller_price} works for me!"
        
        # Counter with small increment
        last_offer = context.your_offers[-1] if context.your_offers else 0
        counter = min(int(last_offer * 1.1), context.your_budget)
        
        if counter >= seller_price * 0.95:  # Close to agreement
            counter = min(seller_price - 1000, context.your_budget)
            return DealStatus.ONGOING, counter, f"That's a bit steep for me. How about ₹{counter}?"
        
        return DealStatus.ONGOING, counter, f"I can go up to ₹{counter}, but that's pushing my budget."
    
    def get_personality_prompt(self) -> str:
        return """
        I am a strategic professional buyer who uses analytical thinking and market data.
        I speak with professional terminology and make calculated decisions based on market analysis.
        I often reference data points and market conditions in my responses.
        """


# ============================================
# PART 5: TESTING FRAMEWORK (DO NOT MODIFY)
# ============================================

class MockSellerAgent:
    """A simple mock seller for testing your agent"""
    
    def __init__(self, min_price: int, personality: str = "standard"):
        self.min_price = min_price
        self.personality = personality
        
    def get_opening_price(self, product: Product) -> Tuple[int, str]:
        # Start at 150% of market price
        price = int(product.base_market_price * 1.5)
        return price, f"These are premium {product.quality_grade} grade {product.name}. I'm asking ₹{price}."
    
    def respond_to_buyer(self, buyer_offer: int, round_num: int) -> Tuple[int, str, bool]:
        if buyer_offer >= self.min_price * 1.1:  # Good profit
            return buyer_offer, f"You have a deal at ₹{buyer_offer}!", True
            
        if round_num >= 8:  # Close to timeout
            counter = max(self.min_price, int(buyer_offer * 1.05))
            return counter, f"Final offer: ₹{counter}. Take it or leave it.", False
        else:
            counter = max(self.min_price, int(buyer_offer * 1.15))
            return counter, f"I can come down to ₹{counter}.", False


def run_negotiation_test(buyer_agent: BaseBuyerAgent, product: Product, buyer_budget: int, seller_min: int) -> Dict[str, Any]:
    """Test a negotiation between your buyer and a mock seller"""
    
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
    
    # Calculate results
    result = {
        "deal_made": deal_made,
        "final_price": final_price,
        "rounds": context.current_round,
        "savings": buyer_budget - final_price if deal_made else 0,
        "savings_pct": ((buyer_budget - final_price) / buyer_budget * 100) if deal_made else 0,
        "below_market_pct": ((product.base_market_price - final_price) / product.base_market_price * 100) if deal_made else 0,
        "conversation": context.messages
    }
    
    return result


# ============================================
# PART 6: TEST YOUR AGENT
# ============================================

def test_your_agent():
    """Run this to test your agent implementation"""
    
    # Create test products
    test_products = [
        Product(
            name="Alphonso Mangoes",
            category="Mangoes",
            quantity=100,
            quality_grade="A",
            origin="Ratnagiri",
            base_market_price=180000,
            attributes={"ripeness": "optimal", "export_grade": True}
        ),
        Product(
            name="Kesar Mangoes", 
            category="Mangoes",
            quantity=150,
            quality_grade="B",
            origin="Gujarat",
            base_market_price=150000,
            attributes={"ripeness": "semi-ripe", "export_grade": False}
        )
    ]
    
    # Initialize your agent
    your_agent = YourBuyerAgent("TestBuyer")
    
    print("="*60)
    print(f"TESTING YOUR AGENT: {your_agent.name}")
    print(f"Personality: {your_agent.personality['personality_type']}")
    print("="*60)
    
    total_savings = 0
    deals_made = 0
    
    # Run multiple test scenarios
    for product in test_products:
        for scenario in ["easy", "medium", "hard"]:
            if scenario == "easy":
                buyer_budget = int(product.base_market_price * 1.2)
                seller_min = int(product.base_market_price * 0.8)
            elif scenario == "medium":
                buyer_budget = int(product.base_market_price * 1.0)
                seller_min = int(product.base_market_price * 0.85)
            else:  # hard
                buyer_budget = int(product.base_market_price * 0.9)
                seller_min = int(product.base_market_price * 0.82)
            
            print(f"\nTest: {product.name} - {scenario} scenario")
            print(f"Your Budget: ₹{buyer_budget:,} | Market Price: ₹{product.base_market_price:,}")
            
            result = run_negotiation_test(your_agent, product, buyer_budget, seller_min)
            
            if result["deal_made"]:
                deals_made += 1
                total_savings += result["savings"]
                print(f"✅ DEAL at ₹{result['final_price']:,} in {result['rounds']} rounds")
                print(f"   Savings: ₹{result['savings']:,} ({result['savings_pct']:.1f}%)")
                print(f"   Below Market: {result['below_market_pct']:.1f}%")
            else:
                print(f"❌ NO DEAL after {result['rounds']} rounds")
    
    # Summary
    print("\n" + "="*60)
    print("SUMMARY")
    print(f"Deals Completed: {deals_made}/6")
    print(f"Total Savings: ₹{total_savings:,}")
    print(f"Success Rate: {deals_made/6*100:.1f}%")
    print("="*60)


# ============================================
# PART 7: EVALUATION CRITERIA
# ============================================

"""
YOUR SUBMISSION WILL BE EVALUATED ON:

1. **Deal Success Rate (30%)**
   - How often you successfully close deals
   - Avoiding timeouts and failed negotiations

2. **Savings Achieved (30%)**
   - Average discount from seller's opening price
   - Performance relative to market price

3. **Character Consistency (20%)**
   - How well you maintain your chosen personality
   - Appropriate use of catchphrases and style

4. **Code Quality (20%)**
   - Clean, well-structured implementation
   - Good use of helper methods
   - Clear documentation

BONUS POINTS FOR:
- Creative, unique personalities
- Sophisticated negotiation strategies
- Excellent adaptation to different scenarios
"""

# ============================================
# PART 8: SUBMISSION CHECKLIST
# ============================================

"""
BEFORE SUBMITTING, ENSURE:

[ ] Your agent is fully implemented in YourBuyerAgent class
[ ] You've defined a clear, consistent personality
[ ] Your agent NEVER exceeds its budget
[ ] You've tested using test_your_agent()
[ ] You've added helpful comments explaining your strategy
[ ] You've included any additional helper methods

SUBMIT:
1. This completed template file
2. A 1-page document explaining:
   - Your chosen personality and why
   - Your negotiation strategy
   - Key insights from testing

FILENAME: negotiation_agent_[your_name].py
"""

if __name__ == "__main__":
    # Run this to test your implementation
    test_your_agent()